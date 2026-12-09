from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from ..constant import LOG, OFFSET_VERTEX_GROUP_NAME

ABS_MARGIN_RATIO = 0.001  # fraction of the target bounding-box diagonal
WEIGHT_LEVELS = 255
LAYER_TOL = 0.02  # fraction of the search cap: hits this close belong to the same layer
CEILING_MARGIN = 0.15  # fraction of the free gap kept between the cage and the opposing surface
MAX_HITS = 8
AUTO_CAP_FACTOR = 3.0  # x median nearest distance
AUTO_CAP_FLOOR = 0.02  # fraction of the target diagonal


@dataclass(slots=True)
class CageFitParams:
    samples_level: int = 2
    margin_ratio: float = 0.05
    search_distance: float = 0.0
    slope: float = 1.0
    fold_limit: float = 0.5  # NEW: fraction of the fold distance; 0 = off
    optimize_offset: bool = True
    verify: bool = True
    max_passes: int = 6


@dataclass(slots=True)
class CageFitResult:
    extrusion: float
    samples: int
    used: int
    conflicts: int
    fold_conflicts: int  # NEW
    cap: float
    overlaps: int
    passes: int


@dataclass(slots=True)
class _Samples:
    lo: np.ndarray  # hard lower bound (local units): clear the owned surface
    want: np.ndarray  # preferred value
    hi: np.ndarray  # hard upper bound: stay below the opposing surface (inf = none)
    used: np.ndarray
    cap: float
    conflicts: int
    per_tri: int
    tris: np.ndarray
    tri_poly: np.ndarray
    edges: np.ndarray
    edge_len: np.ndarray
    n_verts: int
    n_polys: int
    target_bvh: BVHTree
    mean_scale: float
    fold: np.ndarray  # per vertex, local units: distance at which concave neighbours cross


class CageAutoFitService:
    @classmethod
    def fit(cls, context, target, params: CageFitParams) -> CageFitResult | None:
        depsgraph = context.evaluated_depsgraph_get()
        source_bvh, src_normals = cls._source_bvh(depsgraph, target.source_object_list)

        diag = max(target.object.dimensions.length, 1e-6)
        abs_margin = ABS_MARGIN_RATIO * diag

        s = cls._sample_target(target.object, source_bvh, params, diag, abs_margin)
        used = int(s.used.sum())
        if used == 0:
            return None  # nothing related to the target, leave everything untouched

        abs_local = abs_margin / s.mean_scale
        cap_local = s.cap / s.mean_scale

        d, lo, hi, fold_conflicts = cls._vertex_state(s, params.optimize_offset, params.fold_limit)
        if params.optimize_offset:
            d = cls._project(d, lo, hi, s.edges, s.edge_len, params.slope)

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

        return CageFitResult(extrusion, len(s.lo), used, s.conflicts, fold_conflicts, s.cap, overlaps, passes)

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
    def _sample_target(cls, obj, source_bvh: BVHTree, p: CageFitParams, diag: float, abs_margin: float) -> _Samples:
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

        k = p.samples_level + 1
        bary = np.array([(i / k, j / k, (k - i - j) / k) for i in range(k + 1) for j in range(k + 1 - i)])
        u, v, w = (bary[:, i][None, :, None] for i in range(3))
        a, b, c = (co[tris[:, i]][:, None, :] for i in range(3))
        na, nb, nc = (nrm[tris[:, i]][:, None, :] for i in range(3))
        pos = (u * a + v * b + w * c).reshape(-1, 3)
        nor = (u * na + v * nb + w * nc).reshape(-1, 3)
        nor /= np.maximum(np.linalg.norm(nor, axis=1, keepdims=True), 1e-12)

        # Local-space displacement -> world displacement is M3 @ n_local.
        mw = np.array(obj.matrix_world)
        m3, t3 = mw[:3, :3], mw[:3, 3]
        pos_w = pos @ m3.T + t3
        disp = nor @ m3.T
        scale = np.maximum(np.linalg.norm(disp, axis=1), 1e-12)
        dirs = disp / scale[:, None]
        n = len(pos_w)

        # --- 1. Nearest distance: only to find the search cap and drop unrelated samples ---
        search_max = p.search_distance if p.search_distance > 0 else diag
        dist = np.full(n, np.inf)
        for i, q in enumerate(pos_w.tolist()):
            h = source_bvh.find_nearest(q, search_max)
            if h[0] is not None:
                dist[i] = h[3]
        found = np.isfinite(dist)
        if p.search_distance > 0:
            cap = p.search_distance
        elif found.any():
            cap = max(AUTO_CAP_FACTOR * float(np.median(dist[found])), AUTO_CAP_FLOOR * diag)
        else:
            cap = search_max
        used = found & (dist <= cap)

        # --- 2. Walk the displacement line: surfaces leaving a solid (floors) / entering one (obstructions) ---
        lo_w = np.zeros(n)
        want_w = np.zeros(n)
        hi_w = np.full(n, np.inf)
        conflicts = 0
        step = max(1e-6 * cap, 1e-9)
        layer_tol = LAYER_TOL * cap
        pw, dw = pos_w.tolist(), dirs.tolist()
        ratio = p.margin_ratio

        for i in np.nonzero(used)[0].tolist():
            px, py, pz = pw[i]
            dx, dy, dz = dw[i]
            ox, oy, oz = px - dx * cap, py - dy * cap, pz - dz * cap  # start `cap` below the sample
            remaining, t_off = 2.0 * cap, -cap
            exits, enters = [], []
            for _ in range(MAX_HITS):
                h = source_bvh.ray_cast((ox, oy, oz), (dx, dy, dz), remaining)
                if h[0] is None:
                    break
                t = t_off + h[3]
                nd = h[1][0] * dx + h[1][1] * dy + h[1][2] * dz
                (enters if nd < 0.0 else exits).append(t)  # orientation only, no angle threshold
                adv = h[3] + step
                ox, oy, oz = ox + dx * adv, oy + dy * adv, oz + dz * adv
                remaining -= adv
                t_off += adv
                if remaining <= 0.0:
                    break

            if not exits:
                used[i] = False
                continue

            t_near = min(exits, key=abs)  # owned surface
            layer = [t for t in exits if 0.0 <= t - t_near <= layer_tol]  # coincident duplicate layers only
            t_top = max(layer + [t_near])
            h_top = max(t_top, 0.0)
            lo_i = h_top * (1.0 + ratio) + abs_margin

            above = [t for t in enters if t > max(t_top + layer_tol, 0.0)]
            hi_i = np.inf
            if above:
                gap = min(above) - h_top
                hi_i = h_top + gap * (1.0 - CEILING_MARGIN)
                if hi_i < lo_i:  # the owned floor wins, the opposing surface is too close
                    hi_i = lo_i
                    conflicts += 1
            lo_w[i], want_w[i], hi_w[i] = lo_i, lo_i, hi_i

        # --- 3. Fold distance: where concave neighbouring offset points would cross (local space) ---
        edge_vec = co[edges[:, 1]] - co[edges[:, 0]]
        d_nrm = nrm[edges[:, 1]] - nrm[edges[:, 0]]
        denom = np.einsum("ij,ij->i", edge_vec, d_nrm)
        concave = denom < -1e-12
        crossing = np.full(len(edges), np.inf)
        crossing[concave] = -np.einsum("ij,ij->i", edge_vec[concave], edge_vec[concave]) / denom[concave]
        fold = np.full(n_v, np.inf)
        np.minimum.at(fold, edges[:, 0], crossing)
        np.minimum.at(fold, edges[:, 1], crossing)

        target_tris = tris[:, ::-1] if np.linalg.det(m3) < 0.0 else tris
        target_bvh = BVHTree.FromPolygons((co @ m3.T + t3).tolist(), target_tris.tolist(), all_triangles=True)

        return _Samples(
            lo_w / scale,
            want_w / scale,
            hi_w / scale,
            used,
            cap,
            conflicts,
            len(bary),
            tris,
            tri_poly,
            edges,
            edge_len,
            n_v,
            len(mesh.polygons),
            target_bvh,
            float(scale.mean()),
            fold,
        )

    # ------------------------------------------------------------------ solving

    @staticmethod
    def _vertex_state(s: _Samples, optimize: bool, fold_limit: float):
        if not optimize:
            d = np.full(s.n_verts, float(s.want.max()))
            return d, d.copy(), d.copy(), 0

        def reduce(values, ufunc, init):
            per_tri = ufunc.reduce(values.reshape(-1, s.per_tri), axis=1)
            poly = np.full(s.n_polys, init)
            ufunc.at(poly, s.tri_poly, per_tri)
            out = np.full(s.n_verts, init)
            ufunc.at(out, s.tris.ravel(), np.repeat(poly[s.tri_poly], 3))
            return out

        lo = reduce(s.lo, np.maximum, 0.0)
        want = reduce(s.want, np.maximum, 0.0)
        hi = reduce(s.hi, np.minimum, np.inf)

        fold_conflicts = 0
        if fold_limit > 0.0:
            fold = s.fold * fold_limit
            fold_conflicts = int((lo > fold).sum())  # floors that cannot be cleared without folding
            hi = np.minimum(hi, fold)

        hi = np.maximum(hi, lo)  # floors always win
        return np.clip(want, lo, hi), lo, hi, fold_conflicts

    @staticmethod
    def _project(d, lo, hi, edges, edge_len, slope, iters: int = 60) -> np.ndarray:
        """Slope limit in both directions, hard bounds always respected (lo <= d <= hi)."""
        a, b = edges[:, 0], edges[:, 1]
        drop = slope * edge_len
        for _ in range(iters):
            new = d.copy()
            np.maximum.at(new, a, d[b] - drop)  # raise toward neighbours...
            np.maximum.at(new, b, d[a] - drop)
            new = np.minimum(new, hi)  # ...but never through the ceiling
            low = new.copy()
            np.minimum.at(low, a, new[b] + drop)  # lower toward neighbours (concave areas)...
            np.minimum.at(low, b, new[a] + drop)
            new = np.maximum(low, lo)  # ...but never into the owned surface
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
            lo[ids] = np.maximum(lo[ids], np.minimum(d[ids] + inc, np.maximum(d[ids], cap_local)))
            hi = np.maximum(hi, lo)
        return np.clip(d, lo, hi), lo, hi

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
            h = s.target_bvh.ray_cast(c_cent[ci].tolist(), (-n_c).tolist(), reach)  # back along the displacement
            if h[0] is None:
                h = s.target_bvh.find_nearest(c_cent[ci].tolist())
            if h[0] is not None:
                (raise_t if same_side else lower_t).add(h[2])
        return sorted(raise_t), sorted(lower_t), len(pairs)
