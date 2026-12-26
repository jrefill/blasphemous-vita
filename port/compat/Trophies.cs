// The game's achievements as PS Vita trophies, over Radical's SceNpTrophy runtime. The rewriter adds the calls
// (retarget.json, "calls"). On the PC nothing happens, except for a log line each with RADICAL_TROPHIES_TEST=1.
using System.Runtime.CompilerServices;

namespace Radical
{
    public static class Trophy
    {
        [MethodImpl(MethodImplOptions.InternalCall)]
        public static extern bool Unlock(int trophyId);
    }
}

namespace BlasCompat
{
    public static class Trophies
    {
        // port/trophies.py's IDS: AC01..AC44 are 1..44; the game has no AC45, so AC46 is 45. 0, the platinum, comes by itself.
        static int Number(string id)
        {
            if (id == null || id.Length != 4 || id[0] != 'A' || id[1] != 'C') return 0;
            int n = (id[2] - '0') * 10 + (id[3] - '0');
            return n >= 1 && n <= 44 ? n : n == 46 ? 45 : 0;
        }

        // An achievement was just completed. Radical drops repeats and what the console already has.
        public static void Unlocked(string id)
        {
            int n = Number(id);
            if (n > 0) Radical.Trophy.Unlock(n);
        }

        // A save being loaded holds this achievement: one earned before the port had trophies, or on the PC, counts now.
        public static void Loaded(string id, float progress)
        {
            if (progress >= 100f) Unlocked(id);
        }
    }
}
