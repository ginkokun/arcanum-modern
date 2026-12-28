#ifndef ARCANUM_GAME_CAMPAIGN_RESOURCES_H_
#define ARCANUM_GAME_CAMPAIGN_RESOURCES_H_

#include <stdbool.h>
#include <stddef.h>

/* Private queue value, never serialized or used as a slide.mes index. */
#define MODERN_SLIDE_SHROUDED_HILLS_UNRESOLVED (-2928)

/* Restrict repairs to known campaign resources. Other modules can reuse IDs. */
bool campaign_resource_matches(const char* module, const void* data, size_t size, const char* expected);

#endif
