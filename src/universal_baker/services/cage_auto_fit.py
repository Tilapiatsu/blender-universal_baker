from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from ..constant import LOG, OFFSET_VERTEX_GROUP_NAME

ABS_MARGIN_RATIO = 0.001  # fraction of the target bounding-box diagonal
WEIGHT_LEVELS = 255
COS_MIN = 0.3  # below this the source face is ~parallel to the displacement
AUTO_CAP_FACTOR = 3.0  # x median nearest distance
AUTO_CAP_FLOOR = 0.02  # fraction of the target diagonal


@dataclass(slots=True)
class CageFitParams:
    samples_level: int = 2
    margin_ratio: float = 0.05
    search_distance: float = 0.0  # 0 = automatic
    slope: float = 1.0  # max offset change per unit of surface length
    optimize_offset: bool = True
    verify: bool = True
    max_passes: int = 6


@dataclass(slots=True)
class CageFitResult:
    extrusion: float
    samples: int
    used: int
    cap: float
    overlaps: int
    passes: int


@dataclass(slots=True)
class _Samples:
    required: np.ndarray  # world distance along the displacement direction, >= 0
    scale: np.ndarray  # world length of a unit local displacement
    used: np.ndarray
    cap: float
    per_tri: int
    tris: np.ndarray
    tri_poly: np.ndarray
    edges: np.ndarray
    edge_len: np.ndarray
    n_verts: int
    n_polys: int
    target_bvh: BVHTree


class CageAutoFitService:
    @classmethod
    def fit(cls, context, target, params: CageFitParams) -> CageFitResult | None:
        depsgraph = context.evaluated_depsgraph_get()
        source_bvh = cls._source_bvh(depsgraph, target.source_object_list)

        diag = max(target.object.dimensions.length, 1e-6)
        abs_margin = ABS_MARGIN_RATIO * diag

        s = cls._sample_target(target.object, source_bvh, params.samples_level, params.search_distance, diag)
        used = int(s.used.sum())
        if used == 0:
            return None  # nothing related to the target found, leave everything untouched

        mean_scale = float(s.scale.mean())
        abs_local = abs_margin / mean_scale
        cap_local = s.cap / mean_scale

        vert_d = cls._vertex_distances(s, params.margin_ratio, abs_margin, params.slope, params.optimize_offset)

        overlaps, passes, extrusion = 0, 0, 0.0
        for passes in range(1, params.max_passes + 1):
            extrusion, weights = cls._to_weights(vert_d)
            cls._apply(context, target, extrusion, weights)

            if not params.verify:
                break
            centroids = cls._overlap_centroids(context, target, source_bvh)
            overlaps = len(centroids)
            LOG.debug(f"Cage fit pass {passes}: extrusion={extrusion:.5f}, overlapping cage triangles={overlaps}")
            if overlaps == 0 or passes == params.max_passes:
                break
            if params.optimize_offset:
                vert_d = cls._grow(s, vert_d, centroids, abs_local, cap_local, params.slope)
            else:
                vert_d = vert_d * 1.25

        return CageFitResult(extrusion, len(s.required), used, s.cap, overlaps, passes)

    # ------------------------------------------------------------------ geometry

    @staticmethod
    def _world_arrays(mesh: bpy.types.Mesh, matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        mesh.calc_loop_triangles()
        co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
        tris = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get("vertices", tris)
        return co, tris.reshape(-1, 3)

    @classmethod
    def _source_bvh(cls, depsgraph, sources) -> BVHTree:
        verts, tris, offset = [], [], 0
        for obj in sources:
            evaluated = obj.evaluated_get(depsgraph)
            mesh = evaluated.to_mesh()
            try:
                co, tri = cls._world_arrays(mesh, np.array(evaluated.matrix_world))
            finally:
                evaluated.to_mesh_clear()
            verts.append(co)
            tris.append(tri + offset)
            offset += len(co)
        return BVHTree.FromPolygons(np.concatenate(verts).tolist(), np.concatenate(tris).tolist(), all_triangles=True)

    @classmethod
    def _sample_target(cls, obj, source_bvh: BVHTree, level: int, search: float, diag: float) -> _Samples:
        mesh = obj.data
        mesh.calc_loop_triangles()
        n_v, n_t = len(mesh.vertices), len(mesh.loop_triangles)

        co = np.empty(n_v * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64)
        nrm = np.empty(n_v * 3, dtype=np.float32)
        mesh.vertex_normals.foreach_get("vector", nrm)
        nrm = nrm.reshape(-1, 3).astype(np.float64)
        tris = np.empty(n_t * 3, dtype=np.int64)
        mesh.loop_triangles.foreach_get("vertices", tris)
        tris = tris.reshape(-1, 3)
        tri_poly = np.empty(n_t, dtype=np.int64)
        mesh.loop_triangles.foreach_get("polygon_index", tri_poly)
        edges = np.empty(len(mesh.edges) * 2, dtype=np.int64)
        mesh.edges.foreach_get("vertices", edges)
        edges = edges.reshape(-1, 2)
        edge_len = np.linalg.norm(co[edges[:, 1]] - co[edges[:, 0]], axis=1)

        # Barycentric lattice: level 0 = corners, 1 = + edge midpoints, 2 = 10 points, ...
        k = level + 1
        bary = np.array([(i / k, j / k, (k - i - j) / k) for i in range(k + 1) for j in range(k + 1 - i)])
        u, v, w = (bary[:, i][None, :, None] for i in range(3))
        a, b, c = (co[tris[:, i]][:, None, :] for i in range(3))
        na, nb, nc = (nrm[tris[:, i]][:, None, :] for i in range(3))
        pos = (u * a + v * b + w * c).reshape(-1, 3)
        nor = (u * na + v * nb + w * nc).reshape(-1, 3)
        nor /= np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-12)

        # The modifier displaces in local space: world displacement = M3 @ n_local.
        mw = np.array(obj.matrix_world)
        m3, t3 = mw[:3, :3], mw[:3, 3]
        pos_w = pos @ m3.T + t3
        disp = nor @ m3.T
        scale = np.maximum(np.linalg.norm(disp, axis=1), 1e-12)
        dirs = disp / scale[:, None]

        # --- Nearest source surface for every sample (ownership) ---
        n = len(pos_w)
        locs = np.zeros((n, 3))
        nrms = np.zeros((n, 3))
        dist = np.full(n, np.inf)
        search_max = search if search > 0 else diag
        for i, p in enumerate(pos_w.tolist()):
            h = source_bvh.find_nearest(p, search_max)
            if h[0] is not None:
                locs[i], nrms[i], dist[i] = h[0], h[1], h[3]
        found = np.isfinite(dist)

        if search > 0:
            cap = search
        elif found.any():
            cap = max(AUTO_CAP_FACTOR * float(np.median(dist[found])), AUTO_CAP_FLOOR * diag)
        else:
            cap = search_max
        used = found & (dist <= cap)

        # Source treated as two-sided: orient its normal toward the displacement direction.
        to_src = locs - pos_w
        nrms *= np.where(np.einsum("ij,ij->i", nrms, dirs) < 0.0, -1.0, 1.0)[:, None]
        cos = np.einsum("ij,ij->i", nrms, dirs)
        plane = np.einsum("ij,ij->i", to_src, nrms)  # height of the source tangent plane (normal axis)
        point = np.einsum("ij,ij->i", to_src, dirs)  # fallback for near-vertical source faces
        height = np.where(cos > COS_MIN, plane / np.maximum(cos, COS_MIN), point)
        required = np.where(used, np.maximum(height, 0.0), 0.0)

        target_bvh = BVHTree.FromPolygons((co @ m3.T + t3).tolist(), tris.tolist(), all_triangles=True)
        return _Samples(
            required, scale, used, cap, len(bary), tris, tri_poly, edges, edge_len, n_v, len(mesh.polygons), target_bvh
        )

    # ------------------------------------------------------------------ solving

    @classmethod
    def _vertex_distances(cls, s: _Samples, margin_ratio, abs_margin, slope, optimize) -> np.ndarray:
        d_local = (s.required * (1.0 + margin_ratio) + abs_margin) / s.scale
        if not optimize:
            return np.full(s.n_verts, float(d_local.max()))

        # Max over each polygon's samples, then over each vertex's polygons (safe under interpolation).
        tri_max = d_local.reshape(-1, s.per_tri).max(axis=1)
        poly_max = np.zeros(s.n_polys)
        np.maximum.at(poly_max, s.tri_poly, tri_max)
        vert_d = np.zeros(s.n_verts)
        np.maximum.at(vert_d, s.tris.ravel(), np.repeat(poly_max[s.tri_poly], 3))
        return cls._raise_with_slope(vert_d, s.edges, s.edge_len, slope)

    @staticmethod
    def _raise_with_slope(
        d: np.ndarray, edges: np.ndarray, edge_len: np.ndarray, slope: float, max_iters: int = 200
    ) -> np.ndarray:
        """d[a] >= d[b] - slope * len(a, b). Only raises values, so clearance is preserved."""
        a, b = edges[:, 0], edges[:, 1]
        drop = slope * edge_len
        for _ in range(max_iters):
            new = d.copy()
            np.maximum.at(new, a, d[b] - drop)
            np.maximum.at(new, b, d[a] - drop)
            if float((new - d).max()) < 1e-9:
                break
            d = new
        return d

    @staticmethod
    def _to_weights(vert_d: np.ndarray) -> tuple[float, np.ndarray]:
        extrusion = float(max(vert_d.max(), 1e-6))
        w = np.clip(1.0 - vert_d / extrusion, 0.0, 1.0)
        return extrusion, np.floor(w * WEIGHT_LEVELS) / WEIGHT_LEVELS  # floor = more offset = safe

    @classmethod
    def _grow(cls, s: _Samples, vert_d, centroids, abs_local, cap_local, slope) -> np.ndarray:
        """Raise only the base vertices under cage triangles that still hit the sources."""
        tri_ids = []
        for c in centroids.tolist():
            h = s.target_bvh.find_nearest(c)
            if h[0] is not None:
                tri_ids.append(h[2])
        if not tri_ids:
            return vert_d
        ids = np.unique(s.tris[np.unique(tri_ids)].ravel())
        inc = np.maximum(abs_local, 0.25 * vert_d[ids])
        grown = vert_d.copy()
        grown[ids] = np.minimum(vert_d[ids] + inc, np.maximum(vert_d[ids], cap_local))
        return cls._raise_with_slope(grown, s.edges, s.edge_len, slope)

    # ------------------------------------------------------------------ apply / verify

    @classmethod
    def _apply(cls, context, target, extrusion: float, weights: np.ndarray) -> None:
        obj = target.object
        group = obj.vertex_groups.get(OFFSET_VERTEX_GROUP_NAME) or obj.vertex_groups.new(name=OFFSET_VERTEX_GROUP_NAME)
        levels = np.rint(weights * WEIGHT_LEVELS).astype(np.int32)
        for level in np.unique(levels):  # at most 256 calls
            group.add(np.nonzero(levels == level)[0].tolist(), float(level) / WEIGHT_LEVELS, "REPLACE")

        target.settings_cage.cage_extrusion = extrusion  # fires the existing update callbacks
        target.ensure_cage_object()  # re-applies modifier parameters
        context.view_layer.update()

    @staticmethod
    @contextmanager
    def _scene_linked(scene, obj):
        needs_link = not obj.users_collection
        if needs_link:
            scene.collection.objects.link(obj)
        try:
            yield
        finally:
            if needs_link:
                scene.collection.objects.unlink(obj)

    @classmethod
    def _overlap_centroids(cls, context, target, source_bvh: BVHTree) -> np.ndarray:
        """World centroids of the evaluated cage triangles that intersect the sources."""
        cage = target.settings_cage.cage_object_generated
        if cage is None:
            return np.empty((0, 3))
        with cls._scene_linked(context.scene, cage):
            context.view_layer.update()
            evaluated = cage.evaluated_get(context.evaluated_depsgraph_get())
            mesh = evaluated.to_mesh()
            try:
                co, tris = cls._world_arrays(mesh, np.array(evaluated.matrix_world))
            finally:
                evaluated.to_mesh_clear()
        pairs = BVHTree.FromPolygons(co.tolist(), tris.tolist(), all_triangles=True).overlap(source_bvh)
        if not pairs:
            return np.empty((0, 3))
        cage_tris = np.unique(np.array(pairs)[:, 0])
        return co[tris[cage_tris]].mean(axis=1)
