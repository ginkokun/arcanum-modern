/* Private synchronous caller supplies the already-verified fixed local hero.
 * Keep the short-circuit and threshold identical to M13 anim.c. */
#define ROUTE_SURVEY_HERO_CONCEALED_REASON "route_survey_hero_concealed"

static bool route_survey_hero_concealed(int64_t hero)
{
    return critter_is_concealed(hero)
        && basic_skill_training_get(hero, BASIC_SKILL_PROWLING) <= 0;
}
