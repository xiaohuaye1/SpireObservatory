# RNG

Relevant dumps: `rng/dump_rng_il.txt`, `rng/dump_rng.txt`,
`rng/dump_megarandom_il.txt`, `rng/dump_player_rngset_il.txt`,
`rng/dump_run_rngset_il.txt`.

* `MegaCrit.Sts2.Core.Random.MegaRandom` is xoshiro256**.
* The constructor seeds with SplitMix64, using four outputs for s0..s3.
* The save stores `s0`, `s1`, `s2`, `s3` and a `counter`.  The counter is a
  public-call counter: every `NextInt`, `NextFloat`, `NextDouble`,
  `NextUnsignedLong`, `NextBool`, etc. increments it once.
* `Rng.NextFloat(Single)` and `Rng.NextFloat(min,max)` use
  `MegaRandom.NextDouble()` (the top 53 bits), not `MegaRandom.NextFloat()`.
* `Rng.NextInt(min,max)` uses `NextDouble() * (max-min)` truncated to int.
  The game-internal `max` is exclusive.
* `Rng.NextBool` is `MegaRandom.Next(2) == 0`, so it is true when the top bit
  of the raw xoshiro output is 0.  (`MegaRandom.NextBool` itself uses the
  opposite test, but the public Rng wrapper does not call it.)
* `MegaRandom.NextFloat()` (top 24 bits) exists but is not what the public
  reward/shop `NextFloat` calls use.
* Save-file state is the **next** state.  Rewinding 15 draws from the
  reference save reproduces OROBAS's Glass Eye screens; those draws are
  history, not future.
* `sts2.rng.Rng.rewind` reverses the state and decrements the counter;
  `skip` consumes raw outputs without calculating a consumer value.

Relevant formulas:

* `NextDouble() = (NextULongInner() >> 11) * 2^-53`
* `NextFloat(min,max) = f32(d * f32(f32(max) - f32(min)) + f32(min))`
  (the bounds and the width are float32)
* `NextInt(lo, hi) = lo + int(d * (hi - lo))`

Float32 rounding also matters for the potion-odds +/-0.1 update
(`PotionRewardOdds.Roll` uses a float32 0.1 constant).

The RNG implementation is independent of the reward formulas.  See the
`rewards/` dumps for how callers use it.
