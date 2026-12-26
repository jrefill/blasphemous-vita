using UnityEngine;

namespace BlasCompat
{
    // Physics2D queries that fill an array. Unity 2017 hands a null array to the engine unchecked and the game counts on
    // finding nothing; 6000 throws ArgumentNullException. EntityMotionChecker makes its arrays in Start, and a projectile
    // launched on the frame it is made (prayer PR14) snaps to the ground before that.
    public static class Physics2017
    {
        public static int LinecastNonAlloc(Vector2 start, Vector2 end, RaycastHit2D[] results, int layerMask) =>
            results == null ? 0 : Physics2D.LinecastNonAlloc(start, end, results, layerMask);
        public static int RaycastNonAlloc(Vector2 origin, Vector2 direction, RaycastHit2D[] results, float distance, int layerMask) =>
            results == null ? 0 : Physics2D.RaycastNonAlloc(origin, direction, results, distance, layerMask);
        public static int Raycast(Vector2 origin, Vector2 direction, ContactFilter2D filter, RaycastHit2D[] results, float distance) =>
            results == null ? 0 : Physics2D.Raycast(origin, direction, filter, results, distance);
        public static int BoxCastNonAlloc(Vector2 origin, Vector2 size, float angle, Vector2 direction, RaycastHit2D[] results, float distance, int layerMask) =>
            results == null ? 0 : Physics2D.BoxCastNonAlloc(origin, size, angle, direction, results, distance, layerMask);
        public static int OverlapBoxNonAlloc(Vector2 point, Vector2 size, float angle, Collider2D[] results) =>
            results == null ? 0 : Physics2D.OverlapBoxNonAlloc(point, size, angle, results);
        public static int OverlapCircleNonAlloc(Vector2 point, float radius, Collider2D[] results) =>
            results == null ? 0 : Physics2D.OverlapCircleNonAlloc(point, radius, results);
        public static int OverlapCircleNonAlloc(Vector2 point, float radius, Collider2D[] results, int layerMask) =>
            results == null ? 0 : Physics2D.OverlapCircleNonAlloc(point, radius, results, layerMask);
    }
}
