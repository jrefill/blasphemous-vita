using System.Collections.Generic;
using System.Runtime.CompilerServices;
using System.Runtime.InteropServices;
using UnityEngine;

namespace Radical
{
    // Same layouts as in runtime/bindings/physics2d.cpp.
    [StructLayout(LayoutKind.Sequential)]
    public unsafe struct RayBatch
    {
        public Vector3* points;
        public int count;
        public Vector3 before, after;
        public Vector2 dir;
        public float distance;
        public int mask, world, declineTriggers, declineBodies, declineLayers;
    }

    [StructLayout(LayoutKind.Sequential)]
    public struct RayResult
    {
        public RaycastHit2D hit;
        public int found, layer;
    }

    public static unsafe class Physics2D
    {
        [MethodImpl(MethodImplOptions.InternalCall)]
        public static extern int ClosestHits(Component self, RayBatch* batch, RayResult* results);
    }
}

namespace BlasCompat
{
    // The rays of the game's character collision (SmartCollider2D and its subclasses; QuickRays in port/code/Rewriter.cs
    // puts the calls in). Every method gives the game's own result or returns false without having done anything, and the
    // game's own code then runs: when a trigger has to be told, a body pushed or a moving platform noted.
    public static unsafe class Rays
    {
        const int Max = 32;
        // RADICAL_QUICK_RAYS=0 leaves everything to the game's own code, to compare the two.
        static readonly bool Off = System.Environment.GetEnvironmentVariable("RADICAL_QUICK_RAYS") == "0";

        // _GetClosestHitInfo2D: the nearest hit of another object, leaving out hits at the very start of the ray.
        public static bool Closest(Component self, Vector3 origin, Vector3 dir, float distance, int layerMask, bool tellTriggers,
                                   ref RaycastHit2D best)
        {
            if (Off) return false;
            Radical.RayBatch b = default(Radical.RayBatch);
            Radical.RayResult r;
            b.points = &origin; b.count = 1; b.world = 1;
            b.dir = dir; b.distance = distance; b.mask = layerMask; b.declineTriggers = tellTriggers ? 1 : 0;
            int n = Radical.Physics2D.ClosestHits(self, &b, &r);
            if (n < 0) return false;
            best = r.hit;
            return true;
        }

        static int Cast(Component self, List<Vector3> points, Vector3 before, Vector3 after, Vector3 dir, float distance, int mask,
                        bool bodies, int layers, Radical.RayResult* results)
        {
            int n = points.Count;
            Vector3* p = stackalloc Vector3[Max];
            for (int i = 0; i < n; i++) p[i] = points[i];
            Radical.RayBatch b = default(Radical.RayBatch);
            b.points = p; b.count = n; b.before = before; b.after = after;
            b.dir = new Ray(Vector3.zero, dir).direction;
            b.distance = distance; b.mask = mask; b.declineTriggers = 1; b.declineBodies = bodies ? 1 : 0; b.declineLayers = layers;
            return Radical.Physics2D.ClosestHits(self, &b, results);
        }

        // The loop of _DoSolveStaticCollisionSide: which rays touch, and the nearest hit that counts.
        public static bool Side(Component self, IList<Vector3> pointList, IList<bool> contactList, Vector3 skin, Vector3 offset,
                                LayerMask mask, LayerMask moving, float distance, LayerMask oneWay, float threshold,
                                ref float nearest, ref Vector3 normal, ref Vector3 point, ref GameObject other)
        {
            var points = pointList as List<Vector3>; var contacts = contactList as List<bool>;
            if (Off || points == null || contacts == null || points.Count > Max || contacts.Count < points.Count) return false;
            Radical.RayResult* r = stackalloc Radical.RayResult[Max];
            int touching = Cast(self, points, offset, Vector3.zero, skin, distance, mask, true, moving, r);
            if (touching < 0) return false;
            int best = -1;
            for (int i = 0; i < points.Count; i++)
            {
                bool found = r[i].found != 0;
                contacts[i] = found;
                if (!found || !(r[i].hit.distance < nearest)) continue;
                if (((1 << (r[i].layer & 31)) & oneWay) != 0 && !(Vector3.Dot(r[i].hit.normal, -skin.normalized) >= threshold)) continue;
                nearest = r[i].hit.distance;
                best = i;
            }
            if (best < 0) return true;
            point = r[best].hit.point;
            normal = r[best].hit.normal;
            other = r[best].hit.collider.gameObject;
            return true;
        }

        // Before and after every camera each character is put at the position to draw it at and back, mostly where it already is.
        // Writing it anyway costs its colliders an update each time.
        public static void MoveTo(Transform t, Vector3 position)
        {
            Vector3 now = t.position;
            if (Off || now.x != position.x || now.y != position.y || now.z != position.z) t.position = position;
        }

        // The loop of _DoSolveDynamicCollisionSide: the nearest hit along this frame's movement.
        public static bool Moving(Component self, IList<Vector3> pointList, Vector3 move, Vector3 dir, LayerMask mask, float distance,
                                  ref float nearest, ref Vector3 normal, ref Vector3 point)
        {
            var points = pointList as List<Vector3>;
            if (Off || points == null || points.Count > Max) return false;
            Radical.RayResult* r = stackalloc Radical.RayResult[Max];
            int touching = Cast(self, points, Vector3.zero, move, dir, distance, mask, false, 0, r);
            if (touching < 0) return false;
            if (touching == 0) return true;
            for (int i = 0; i < points.Count; i++)
            {
                if (r[i].found == 0 || !(r[i].hit.distance < nearest)) continue;
                nearest = r[i].hit.distance;
                point = r[i].hit.point;
                normal = r[i].hit.normal;
            }
            return true;
        }
    }
}
