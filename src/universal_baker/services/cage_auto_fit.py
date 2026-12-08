from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from ..constant import LOG, OFFSET_VERTEX_GROUP_NAME

ABS_MARGIN_RATIO = 0.001  # fraction of the target bounding-box diagonal
WEIGHT_LEVELS = 255


@dataclass(slots=True)
class CageFitParams:
    samples_level: int = 2
    margin_ratio: float = 0.05
    search_distance: float = 0.0  # 0 = target bounding-box diagonal
    smooth_iterations: int = 2
    optimize_offset: bool = True
    verify: bool = True
    max_passes: int = 4


@dataclass(slots=True)
class CageFitResult:
    extrusion: float
    samples: int
    hits: int
    overlaps: int
    passes: int


@dataclass(slots=True)
class _Samples:
    required: np.ndarray  # world distance along displacement dir (>= 0)
    scale: np.ndarray  # world length of a unit local displacement
    hit: np.ndarray
    per_tri: int
    tris: np.ndarray
    tri_poly: np.ndarray
    edges: np.ndarray
    n_verts: int
    n_polys: int


class CageAutoFitService:
    @classmethod
    def fit(cls, context, target, params: CageFitParams) -> CageFitResult | None:
        sources = target.source_object_list
        depsgraph = context.evaluated_depsgraph_get()
        bvh = cls._source_bvh(depsgraph, sources)

        diag = max(target.object.dimensions.length, 1e-6)
        abs_margin = ABS_MARGIN_RATIO * diag
        search = params.search_distance or diag

        samples = cls._sample_target(target.object, bvh, params.samples_level, search)
        hits = int(samples.hit.sum())
        if hits == 0:
            return None  # nothing within range, don't touch anything

        margin_ratio = params.margin_ratio
        overlaps = 0
        passes = 0
        extrusion = 0.0

        for passes in range(1, params.max_passes + 1):
            extrusion, weights = cls._solve(
                samples, margin_ratio, abs_margin, params.smooth_iterations, params.optimize_offset
            )
            cls._apply(context, target, extrusion, weights)

            if not params.verify:
                break
            overlaps = cls._count_overlaps(context, target, bvh)
            LOG.debug(f"Cage fit pass {passes}: extrusion={extrusion:.5f}, overlaps={overlaps}")
            if overlaps == 0:
                break
            margin_ratio = margin_ratio * 2.0 + 0.05
            abs_margin *= 2.0

        return CageFitResult(extrusion, len(samples.required), hits, overlaps, passes)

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
    def _sample_target(cls, obj, bvh: BVHTree, level: int, search: float) -> _Samples:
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

        # Barycentric lattice: level 0 = corners, 1 = + edge midpoints, 2 = 10 points, ...
        k = level + 1
        bary = np.array([(i / k, j / k, (k - i - j) / k) for i in range(k + 1) for j in range(k + 1 - i)])
        u, v, w = (bary[:, i][None, :, None] for i in range(3))
        a, b, c = (co[tris[:, i]][:, None, :] for i in range(3))
        na, nb, nc = (nrm[tris[:, i]][:, None, :] for i in range(3))
        pos = (u * a + v * b + w * c).reshape(-1, 3)
        nor = (u * na + v * nb + w * nc).reshape(-1, 3)
        nor /= np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-12)

        # The modifier displaces in local space, so the world displacement is M3 @ n_local.
        mw = np.array(obj.matrix_world)
        pos_w = pos @ mw[:3, :3].T + mw[:3, 3]
        disp = nor @ mw[:3, :3].T
        scale = np.maximum(np.linalg.norm(disp, axis=1), 1e-12)
        dirs = disp / scale[:, None]

        # Ray from `search` above the sample back to it: first hit = outermost source surface.
        starts = (pos_w + dirs * search).tolist()
        backs = (-dirs).tolist()
        required = np.zeros(len(starts))
        hit = np.zeros(len(starts), dtype=bool)
        for i in range(len(starts)):
            h = bvh.ray_cast(starts[i], backs[i], search)
            if h[0] is not None:
                required[i] = search - h[3]
                hit[i] = True

        return _Samples(required, scale, hit, len(bary), tris, tri_poly, edges.reshape(-1, 2), n_v, len(mesh.polygons))

    # ------------------------------------------------------------------ solving

    @staticmethod
    def _solve(s: _Samples, margin_ratio, abs_margin, smooth_iterations, optimize):
        d_local = (s.required * (1.0 + margin_ratio) + abs_margin) / s.scale
        extrusion = float(max(d_local.max(), 1e-6))

        if not optimize:
            return extrusion, np.zeros(s.n_verts)

        # Max over each polygon's samples, then over each vertex's polygons.
        tri_max = d_local.reshape(-1, s.per_tri).max(axis=1)
        poly_max = np.zeros(s.n_polys)
        np.maximum.at(poly_max, s.tri_poly, tri_max)
        vert_d = np.zeros(s.n_verts)
        np.maximum.at(vert_d, s.tris.ravel(), np.repeat(poly_max[s.tri_poly], 3))

        # Upward-only relaxation: smoother weights, can only move the cage farther out.
        e0, e1 = s.edges[:, 0], s.edges[:, 1]
        count = np.zeros(s.n_verts)
        np.add.at(count, e0, 1)
        np.add.at(count, e1, 1)
        for _ in range(smooth_iterations):
            acc = np.zeros(s.n_verts)
            np.add.at(acc, e0, vert_d[e1])
            np.add.at(acc, e1, vert_d[e0])
            avg = np.divide(acc, count, out=vert_d.copy(), where=count > 0)
            vert_d = np.maximum(vert_d, avg)

        w = np.clip(1.0 - vert_d / extrusion, 0.0, 1.0)
        return extrusion, np.floor(w * WEIGHT_LEVELS) / WEIGHT_LEVELS  # floor = more offset = safe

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
    def _count_overlaps(cls, context, target, source_bvh: BVHTree) -> int:
        cage = target.settings_cage.cage_object_generated
        if cage is None:
            return 0
        with cls._scene_linked(context.scene, cage):
            context.view_layer.update()
            evaluated = cage.evaluated_get(context.evaluated_depsgraph_get())
            mesh = evaluated.to_mesh()
            try:
                co, tris = cls._world_arrays(mesh, np.array(evaluated.matrix_world))
            finally:
                evaluated.to_mesh_clear()
        cage_bvh = BVHTree.FromPolygons(co.tolist(), tris.tolist(), all_triangles=True)
        return len(cage_bvh.overlap(source_bvh))
