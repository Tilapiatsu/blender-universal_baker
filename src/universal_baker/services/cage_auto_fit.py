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
COS_FACING = 0.5  # occlusion rays only count surfaces facing them (n.ray < -COS_FACING)
AUTO_CAP_FACTOR = 3.0  # x median nearest distance
AUTO_CAP_FLOOR = 0.02  # fraction of the target diagonal
DEBUG_PREFIX = "UBK_DBG_"


@dataclass(slots=True)
class CageFitParams:
    samples_level: int = 2
    margin_ratio: float = 0.05
    search_distance: float = 0.0  # 0 = automatic
    slope: float = 1.0  # max offset change per unit of surface length
    fold_limit: float = 0.5  # 0 = off. Fraction of the distance where concave neighbours cross
    occlusion: float = 0.0  # 0 = off. Fraction of the free room above the clearance that may be used
    cone_angle: float = 25.0  # degrees
    cone_rays: int = 8
    optimize_offset: bool = True
    verify: bool = True
    max_passes: int = 4
    gap_share: float = 0.5  # 0 = off. Fraction of the distance to the opposing surface the cage may use
    min_offset: float = 0.0  # world units, floor for the offset in free areas
    debug: bool = False


@dataclass(slots=True)
class CageFitResult:
    extrusion: float
    samples: int
    used: int
    lowered: int  # vertices pulled down by an upper limit
    conflicts: int  # vertices where an upper limit is below the clearance (clearance wins)
    cap: float
    overlaps: int
    passes: int


@dataclass(slots=True)
class _Samples:
    required: np.ndarray  # world distance along the displacement direction, >= 0
    scale: np.ndarray  # world length of a unit local displacement (per sample)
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
    vpos_w: np.ndarray  # per vertex
    vdir: np.ndarray
    vscale: np.ndarray
    fold: np.ndarray  # per vertex, local units: distance where concave neighbours cross


class CageAutoFitService:
    @classmethod
    def fit(cls, context, target, params: CageFitParams) -> CageFitResult | None:
        depsgraph = context.evaluated_depsgraph_get()
        source_bvh, src_normals = cls._source_bvh(depsgraph, target.source_object_list)

        diag = max(target.object.dimensions.length, 1e-6)
        abs_margin = ABS_MARGIN_RATIO * diag

        s = cls._sample_target(target.object, source_bvh, params, diag)
        used = int(s.used.sum())
        if used == 0:
            return None  # nothing related to the target, leave everything untouched

        mean_scale = float(s.scale.mean())
        abs_local = abs_margin / mean_scale
        cap_local = s.cap / mean_scale

        base = cls._base_distances(s, params.margin_ratio, abs_margin, params.optimize_offset)
        if params.optimize_offset and params.min_offset > 0.0:
            base = np.maximum(base, params.min_offset / mean_scale)

        lowered = conflicts = 0
        hi = cap = base
        lo = base
        if params.optimize_offset:
            d = cls._raise_with_slope(base, s.edges, s.edge_len, params.slope)  # smooth clearance field
            hi, cap, conflicts = cls._upper_bound(s, base, params, source_bvh)
            lo = np.minimum(base, hi)  # clearance only as far as separation allows
            lowered = int((d > hi + 1e-12).sum())
            d = cls._project(np.minimum(d, hi), lo, hi, s.edges, s.edge_len, params.slope)
        else:
            d = base

        overlaps, passes, extrusion = 0, 0, 0.0
        for passes in range(1, params.max_passes + 1):
            extrusion, weights = cls._to_weights(d)
            cls._apply(context, target, extrusion, weights)

            if not params.verify:
                break
            raise_t, lower_t, overlaps = cls._classify_overlaps(context, target, source_bvh, src_normals, s)
            LOG.debug(
                f"Cage fit pass {passes}: extrusion={extrusion:.5f}, overlaps={overlaps} "
                f"(raise={len(raise_t)}, lower={len(lower_t)})"
            )
            if overlaps == 0 or passes == params.max_passes or not params.optimize_offset:
                break
            d, lo, hi = cls._adjust(s, d, lo, hi, raise_t, lower_t, abs_local, cap_local)
            d = cls._project(d, lo, hi, s.edges, s.edge_len, params.slope)

        cls._write_debug(
            target.object,
            {"CLEARANCE": base, "UPPER": cap, "RESULT": d} if params.debug else None,
            extrusion,
        )
        return CageFitResult(extrusion, len(s.required), used, lowered, conflicts, s.cap, overlaps, passes)

    # ------------------------------------------------------------------ geometry

    @staticmethod
    def _world_arrays(mesh: bpy.types.Mesh, matrix: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        mesh.calc_loop_triangles()
        co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get("co", co)
        co = co.reshape(-1, 3).astype(np.float64) @ matrix[:3, :3].T + matrix[:3, 3]
        tris = np.empty(len(mesh.loop_triangles) * 3, dtype=np.int32)
        mesh.loop_triangles.foreach_get("vertices", tris)
        tris = tris.reshape(-1, 3)
        if np.linalg.det(matrix[:3, :3]) < 0.0:  # mirrored object: keep outward winding
            tris = tris[:, ::-1]
        return co, np.ascontiguousarray(tris)

    @classmethod
    def _source_bvh(cls, depsgraph, sources) -> tuple[BVHTree, np.ndarray]:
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
        co_all, tri_all = np.concatenate(verts), np.concatenate(tris)
        v0, v1, v2 = (co_all[tri_all[:, i]] for i in range(3))
        normals = np.cross(v1 - v0, v2 - v0)
        normals /= np.maximum(np.linalg.norm(normals, axis=1, keepdims=True), 1e-12)
        bvh = BVHTree.FromPolygons(co_all.tolist(), tri_all.tolist(), all_triangles=True)
        return bvh, normals

    @classmethod
    def _sample_target(cls, obj, source_bvh: BVHTree, p: CageFitParams, diag: float) -> _Samples:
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
        edge_vec = co[edges[:, 1]] - co[edges[:, 0]]
        edge_len = np.linalg.norm(edge_vec, axis=1)

        # Barycentric lattice: level 0 = corners, 1 = + edge midpoints, 2 = 10 points, ...
        k = p.samples_level + 1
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
        n = len(pos_w)

        # --- Nearest source surface owns each sample ---
        search_max = p.search_distance if p.search_distance > 0 else diag
        locs = np.zeros((n, 3))
        nrms = np.zeros((n, 3))
        dist = np.full(n, np.inf)
        for i, q in enumerate(pos_w.tolist()):
            h = source_bvh.find_nearest(q, search_max)
            if h[0] is not None:
                locs[i], nrms[i], dist[i] = h[0], h[1], h[3]
        found = np.isfinite(dist)
        if p.search_distance > 0:
            cap = p.search_distance
        elif found.any():
            cap = max(AUTO_CAP_FACTOR * float(np.median(dist[found])), AUTO_CAP_FLOOR * diag)
        else:
            cap = search_max
        used = found & (dist <= cap)

        # Source treated as two-sided: orient its normal toward the displacement direction.
        to_src = locs - pos_w
        nrms *= np.where(np.einsum("ij,ij->i", nrms, dirs) < 0.0, -1.0, 1.0)[:, None]
        cos = np.einsum("ij,ij->i", nrms, dirs)
        plane = np.einsum("ij,ij->i", to_src, nrms)
        point = np.einsum("ij,ij->i", to_src, dirs)
        height = np.where(cos > COS_MIN, plane / np.maximum(cos, COS_MIN), point)
        required = np.where(used, np.maximum(height, 0.0), 0.0)

        # --- Per-vertex data for the upper limits ---
        vdisp = nrm @ m3.T
        vscale = np.maximum(np.linalg.norm(vdisp, axis=1), 1e-12)
        vdir = vdisp / vscale[:, None]
        vpos_w = co @ m3.T + t3

        # Fold distance: where concave neighbouring offset points would cross (local space).
        denom = np.einsum("ij,ij->i", edge_vec, nrm[edges[:, 1]] - nrm[edges[:, 0]])
        concave = denom < -1e-12
        crossing = np.full(len(edges), np.inf)
        crossing[concave] = -np.einsum("ij,ij->i", edge_vec[concave], edge_vec[concave]) / denom[concave]
        fold = np.full(n_v, np.inf)
        np.minimum.at(fold, edges[:, 0], crossing)
        np.minimum.at(fold, edges[:, 1], crossing)

        target_tris = tris[:, ::-1] if np.linalg.det(m3) < 0.0 else tris
        target_bvh = BVHTree.FromPolygons((vpos_w).tolist(), target_tris.tolist(), all_triangles=True)

        return _Samples(
            required=required,
            scale=scale,
            used=used,
            cap=cap,
            per_tri=len(bary),
            tris=tris,
            tri_poly=tri_poly,
            edges=edges,
            edge_len=edge_len,
            n_verts=n_v,
            n_polys=len(mesh.polygons),
            target_bvh=target_bvh,
            vpos_w=vpos_w,
            vdir=vdir,
            vscale=vscale,
            fold=fold,
        )

    # ------------------------------------------------------------------ solving

    @staticmethod
    def _base_distances(s: _Samples, margin_ratio, abs_margin, optimize) -> np.ndarray:
        """Hard clearance per vertex: max over every polygon touching it (valid under interpolation)."""
        d_local = (s.required * (1.0 + margin_ratio) + abs_margin) / s.scale
        if not optimize:
            return np.full(s.n_verts, float(d_local.max()))
        tri_max = d_local.reshape(-1, s.per_tri).max(axis=1)
        poly_max = np.zeros(s.n_polys)
        np.maximum.at(poly_max, s.tri_poly, tri_max)
        base = np.zeros(s.n_verts)
        np.maximum.at(base, s.tris.ravel(), np.repeat(poly_max[s.tri_poly], 3))
        return base

    @classmethod
    def _upper_bound(cls, s: _Samples, base: np.ndarray, p: CageFitParams, source_bvh: BVHTree):
        cap = np.full(s.n_verts, np.inf)
        if p.gap_share > 0.0:
            cap = np.minimum(cap, cls._separation_cap(s, p))
        if p.fold_limit > 0.0:
            cap = np.minimum(cap, s.fold * p.fold_limit)
        if p.occlusion > 0.0:
            cap = np.minimum(cap, cls._occlusion_cap(s, base, p, source_bvh))
        # The ceiling wins: clearance is sacrificed where the cage would cross an opposing surface.
        return cap, cap, int((cap < base).sum())

    @staticmethod
    def _occlusion_cap(s: _Samples, base: np.ndarray, p: CageFitParams, source_bvh: BVHTree) -> np.ndarray:
        """base + occlusion * free room above the cleared position (robust low percentile over a cone)."""
        n = s.n_verts
        start = s.vpos_w + s.vdir * (base * s.vscale)[:, None]

        helper = np.zeros((n, 3))
        flat = np.abs(s.vdir[:, 0]) < 0.9
        helper[flat, 0] = 1.0
        helper[~flat, 1] = 1.0
        tangent = np.cross(s.vdir, helper)
        tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-12)
        bitangent = np.cross(s.vdir, tangent)

        k = max(p.cone_rays, 1)
        polar = np.concatenate(([0.0], np.radians(p.cone_angle) * np.sqrt((np.arange(k) + 0.5) / k)))
        azim = np.concatenate(([0.0], np.arange(k) * 2.399963))
        rays = np.cos(polar)[None, :, None] * s.vdir[:, None, :] + np.sin(polar)[None, :, None] * (
            np.cos(azim)[None, :, None] * tangent[:, None, :] + np.sin(azim)[None, :, None] * bitangent[:, None, :]
        )

        used_tri = s.used.reshape(-1, s.per_tri).any(axis=1)
        vertex_used = np.zeros(n, dtype=bool)
        vertex_used[s.tris[used_tri].ravel()] = True

        room = np.full((n, k + 1), np.inf)
        starts, ray_list, cos_polar = start.tolist(), rays.tolist(), np.cos(polar)
        for i in np.nonzero(vertex_used)[0].tolist():
            for j in range(k + 1):
                d = ray_list[i][j]
                h = source_bvh.ray_cast(starts[i], d, s.cap)
                if h[0] is None:
                    continue
                nd = h[1][0] * d[0] + h[1][1] * d[1] + h[1][2] * d[2]
                if nd < -COS_FACING:  # only surfaces facing the cage
                    room[i, j] = h[3] * cos_polar[j]  # room along the displacement direction

        second = np.partition(room, 1, axis=1)[:, 1]  # needs two rays to agree
        return base + p.occlusion * second / s.vscale

    @staticmethod
    def _separation_cap(s: _Samples, p: CageFitParams) -> np.ndarray:
        """gap_share x distance to the nearest opposing surface of the TARGET itself (cone of rays).

        Uses only the low poly, so overlapping or clipping high-poly geometry cannot disturb it.
        """
        n = s.n_verts
        eps = 5e-4 * s.cap
        start = s.vpos_w + s.vdir * eps

        helper = np.zeros((n, 3))
        flat = np.abs(s.vdir[:, 0]) < 0.9
        helper[flat, 0] = 1.0
        helper[~flat, 1] = 1.0
        tangent = np.cross(s.vdir, helper)
        tangent /= np.maximum(np.linalg.norm(tangent, axis=1, keepdims=True), 1e-12)
        bitangent = np.cross(s.vdir, tangent)

        k = max(p.cone_rays, 1)
        polar = np.concatenate(([0.0], np.radians(p.cone_angle) * np.sqrt((np.arange(k) + 0.5) / k)))
        azim = np.concatenate(([0.0], np.arange(k) * 2.399963))
        rays = np.cos(polar)[None, :, None] * s.vdir[:, None, :] + np.sin(polar)[None, :, None] * (
            np.cos(azim)[None, :, None] * tangent[:, None, :] + np.sin(azim)[None, :, None] * bitangent[:, None, :]
        )

        gap = np.full(n, np.inf)
        starts, ray_list, cos_polar = start.tolist(), rays.tolist(), np.cos(polar)
        for i in range(n):
            best = np.inf
            for j in range(k + 1):
                h = s.target_bvh.ray_cast(starts[i], ray_list[i][j], s.cap)
                if h[0] is not None:
                    best = min(best, (h[3] + eps) * cos_polar[j])  # room along the displacement direction
            gap[i] = best

        return p.gap_share * gap / s.vscale

    @staticmethod
    def _raise_with_slope(d, edges, edge_len, slope, max_iters: int = 200) -> np.ndarray:
        """d[a] >= d[b] - slope * len(a, b). Only raises values."""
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
    def _project(d, lo, hi, edges, edge_len, slope, iters: int = 60) -> np.ndarray:
        """Slope limit in both directions, hard bounds respected (lo <= d <= hi)."""
        a, b = edges[:, 0], edges[:, 1]
        drop = slope * edge_len
        for _ in range(iters):
            new = d.copy()
            np.maximum.at(new, a, d[b] - drop)
            np.maximum.at(new, b, d[a] - drop)
            new = np.minimum(new, hi)
            low = new.copy()
            np.minimum.at(low, a, new[b] + drop)
            np.minimum.at(low, b, new[a] + drop)
            new = np.maximum(low, lo)
            if float(np.abs(new - d).max()) < 1e-9:
                d = new
                break
            d = new
        return d

    @staticmethod
    def _to_weights(d: np.ndarray) -> tuple[float, np.ndarray]:
        extrusion = float(max(d.max(), 1e-6))
        w = np.clip(1.0 - d / extrusion, 0.0, 1.0)
        return extrusion, np.floor(w * WEIGHT_LEVELS) / WEIGHT_LEVELS  # floor = more offset = safe

    @staticmethod
    def _adjust(s: _Samples, d, lo, hi, raise_tris, lower_tris, abs_local, cap_local):
        """Raise vertices where the cage is inside its own surface, lower where it pierces an opposing one."""
        lo, hi = lo.copy(), hi.copy()
        lower_ids = np.unique(s.tris[lower_tris].ravel()) if lower_tris else np.empty(0, dtype=np.int64)
        if len(lower_ids):
            dec = np.maximum(abs_local, 0.25 * d[lower_ids])
            hi[lower_ids] = np.minimum(hi[lower_ids], np.maximum(lo[lower_ids], d[lower_ids] - dec))
        if raise_tris:
            ids = np.setdiff1d(np.unique(s.tris[raise_tris].ravel()), lower_ids)
            inc = np.maximum(abs_local, 0.25 * d[ids])
            raised = np.minimum(d[ids] + inc, np.maximum(d[ids], cap_local))
            lo[ids] = np.maximum(lo[ids], np.minimum(raised, hi[ids]))  # never above the separation ceiling
        lo = np.minimum(lo, hi)
        return np.clip(d, lo, hi), lo, hi

    # ------------------------------------------------------------------ apply / verify / debug

    @staticmethod
    def _write_group(obj, name: str, weights: np.ndarray) -> None:
        group = obj.vertex_groups.get(name) or obj.vertex_groups.new(name=name)
        levels = np.rint(np.clip(weights, 0.0, 1.0) * WEIGHT_LEVELS).astype(np.int32)
        for level in np.unique(levels):  # at most 256 calls
            group.add(np.nonzero(levels == level)[0].tolist(), float(level) / WEIGHT_LEVELS, "REPLACE")

    @classmethod
    def _write_debug(cls, obj, fields: dict[str, np.ndarray] | None, extrusion: float) -> None:
        for group in [g for g in obj.vertex_groups if g.name.startswith(DEBUG_PREFIX)]:
            obj.vertex_groups.remove(group)
        if not fields:
            return
        for name, values in fields.items():  # each shown as a fraction of the extrusion, white = unbounded
            frac = np.where(np.isfinite(values), values, extrusion) / max(extrusion, 1e-12)
            cls._write_group(obj, DEBUG_PREFIX + name, frac)

    @classmethod
    def _apply(cls, context, target, extrusion: float, weights: np.ndarray) -> None:
        cls._write_group(target.object, OFFSET_VERTEX_GROUP_NAME, weights)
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
    def _classify_overlaps(cls, context, target, source_bvh, src_normals, s: _Samples):
        """Return (target tris to raise, target tris to lower, overlap pair count)."""
        cage = target.settings_cage.cage_object_generated
        if cage is None:
            return [], [], 0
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
            return [], [], 0

        v0, v1, v2 = (co[tris[:, i]] for i in range(3))
        c_norm = np.cross(v1 - v0, v2 - v0)
        c_norm /= np.maximum(np.linalg.norm(c_norm, axis=1, keepdims=True), 1e-12)
        c_cent = (v0 + v1 + v2) / 3.0
        reach = 2.0 * s.cap

        raise_t, lower_t = set(), set()
        for ci, si in pairs:
            n_c = c_norm[ci]
            same_side = float(src_normals[si] @ n_c) >= 0.0  # source faces like the cage -> cage is inside it
            h = s.target_bvh.ray_cast(c_cent[ci].tolist(), (-n_c).tolist(), reach)
            if h[0] is None:
                h = s.target_bvh.find_nearest(c_cent[ci].tolist())
            if h[0] is not None:
                (raise_t if same_side else lower_t).add(h[2])
        return sorted(raise_t), sorted(lower_t), len(pairs)
