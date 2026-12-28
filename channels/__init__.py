"""Channel registry for MattFlix.

Numbered channels are CH 01-CH 18 (entertainment and news), CH 19 Fireplace
24/7, CH 25 Bible Stories TV, CH 26 The Classics, plus the utility channels
CH 97 Daily Briefing Broadcast, CH 98 Interactive Daily Dashboard and CH 99
Customer Information Network.  Shuffle is a mode, not a numbered channel.
CH 00 is VulnWatch: a read-only broadcast during normal surfing and an
interactive gateway when explicitly selected in the guide.  Extra, story and
utility channels are excluded from entertainment shuffle; all registered
channels appear in the guide and manual navigation.  The registry is
data-driven so a guide can scroll through ninety-nine or more channels in the
future without changing the navigation code.
"""

from __future__ import annotations

import importlib
import os
import random
from typing import Any, Dict, Iterable, List, Optional, Set

from aviation import AVIATION_CHANNEL_META
from live_sources import LIVE_CHANNEL_META
from cinema import CINEMA_CHANNELS

CHANNELS: List[Dict[str, str]] = [
    {"key": "mice", "number": "1", "name": "Mouse Hunt", "station": "MICE", "tagline": "Scurrying mice, cheese, twitching whiskers, and very good hiding spots."},
    {"key": "aquarium", "number": "2", "name": "Fish Tank", "station": "FISH", "tagline": "A sandy floor, rocks, coral, swaying seaweed, fish schools, crabs, and bubbles."},
    {"key": "birds", "number": "3", "name": "Bird Watch", "station": "BIRD", "tagline": "A woodland watch with trees, branches, clouds, nests, flying birds, and falling feathers."},
    {"key": "bugs", "number": "4", "name": "Bug Invasion", "station": "BUGS", "tagline": "A miniature garden of flowers, grass, spiderwebs, butterflies, ants, and fireflies."},
    {"key": "space", "number": "5", "name": "Space Cats", "station": "SPACE", "tagline": "Planets, Saturn-like rings, starfields, comets, spaceships, UFOs, and astronaut cats."},
    {"key": "fireplace", "number": "6", "name": "Cozy Fireplace", "station": "FIRE", "category": "ambient", "tagline": "A year-round cabin hearth: stone fireplace, warm flames, seasonal window, stacked firewood, rug, and a sleeping cat."},
    {"key": "laser", "number": "7", "name": "Laser Chase", "station": "LASR", "tagline": "Bonus channel: one bright dot. Smooth moves. Total cat focus."},
    {"key": "winter", "number": "8", "name": "Winter Wonderland", "station": "WINT", "tagline": "Bonus channel: snow, trees, birds, running mice, and a Santa hat."},
    {"key": "city", "number": "9", "name": "Cat City", "station": "CITY", "tagline": "Bonus channel: cats on patrol, chasing, napping, stretching, and plotting."},
    {"key": "rainforest", "number": "10", "name": "Rainforest", "station": "RAIN", "tagline": "Layered jungle scenery, parrots, butterflies, frogs, rain, and animated waterfalls."},
    {"key": "deepsea", "number": "11", "name": "Deep Sea", "station": "DEEP", "tagline": "Bioluminescent jellyfish, squid, anglerfish, bubbles, and underwater currents."},
    {"key": "farm", "number": "12", "name": "Farm Life", "station": "FARM", "tagline": "Barn, chickens, rabbits, butterflies, swaying crops, and moving tractors."},
    {"key": "maze", "number": "13", "name": "Mouse Maze", "station": "MAZE", "tagline": "Procedurally generated solvable mazes, autonomous mice, and cheese collection."},
    {"key": "haunted", "number": "14", "name": "Haunted House", "station": "HAUN", "tagline": "Haunted mansion, bats, friendly ghosts, spiders, drifting fog, and moonlight."},
    {"key": "dinosaur", "number": "15", "name": "Dinosaur World", "station": "DINO", "tagline": "Prehistoric vegetation, walking dinosaurs, flying reptiles, and animated volcanoes."},
    {"key": "duckpond", "number": "16", "name": "Duck Pond", "station": "DUCK", "tagline": "Ducks, ducklings, frogs, lily pads, dragonflies, fish, and water ripples."},
    {"key": "arcade", "number": "17", "name": "MattFlix Arcade", "station": "ARCD", "tagline": "Original retro arcade action: moving sprites, collectibles, and colorful effects."},
    {"key": "news", "number": "18", "name": "MattFlix News Network", "station": "NEWS", "tagline": "Real headlines from verified public feeds, read by fictional cat anchors Walter Catkite and Katie Purric."},
]

# Additional registered channels outside the core CH 01-CH 18 lineup.  They
# are tunable by number or alias, appear in the guide, and are excluded from
# automatic shuffle.
EXTRA_CHANNELS: List[Dict[str, str]] = [
    {"key": "fireplace247", "number": "19", "name": "Fireplace 24/7", "station": "FLAME", "category": "ambient", "tagline": "A full-screen, non-repeating burning fireplace with layered flames, large logs, embers, ash and rising sparks."},
]

# Story channels (CH 25 Bible Stories TV, CH 26 The Classics).  Kept separate
# from the CH 01-CH 18 rotation so story pacing never enters automatic shuffle.
STORY_CHANNELS: List[Dict[str, str]] = [
    {"key": "bible", "number": "25", "name": "Bible Stories TV", "station": "BIBLE", "tagline": "Animated read-along Bible stories: the nativity, David and Goliath, and the Sermon on the Mount."},
    {"key": "classics", "number": "26", "name": "The Classics", "station": "CLAS", "tagline": "Animated graphic-novel philosophy and allegory: Plato, Socrates, Augustine and Bunyan."},
]

# Ambient Collection: relaxing ambient television.  Existing CH 06 Cozy
# Fireplace and CH 19 Fireplace 24/7 carry the ambient category; these are
# the additional ambient channels on available channel numbers.
AMBIENT_CHANNELS: List[Dict[str, str]] = [
    {"key": "rainy_night", "number": "20", "name": "Rainy Night", "station": "RAINY", "category": "ambient", "tagline": "Soft rain on the roof, wet city lights, puddles and a warm window in the dark."},
    {"key": "old_library", "number": "21", "name": "The Old Library", "station": "LIBRY", "category": "ambient", "tagline": "Tall bookshelves, a rain-streaked window, a warm reading lamp and drifting dust motes."},
    {"key": "midnight_express", "number": "22", "name": "Midnight Express", "station": "EXPRS", "category": "ambient", "tagline": "A quiet night train carriage with rain on the glass and town lights passing by."},
    {"key": "mountain_retreat", "number": "23", "name": "Mountain Retreat", "station": "MTN", "category": "ambient", "tagline": "Parallax mountain ridges, pines, a still lake and a cabin under a slowly turning sky."},
    {"key": "late_night_cafe", "number": "24", "name": "Late Night Cafe", "station": "CAFE", "category": "ambient", "tagline": "A warm all-night cafe: pendant lamps, a rainy window, a cup of coffee and slow steam."},
    {"key": "lighthouse", "number": "27", "name": "Lighthouse", "station": "LIGHT", "category": "ambient", "tagline": "A lighthouse on the rocks, a slow sweeping beam, stars and rippling sea reflections."},
    {"key": "zen_garden", "number": "28", "name": "Zen Garden", "station": "ZEN", "category": "ambient", "tagline": "Raked sand, bamboo, a stone lantern, drifting leaves and koi in a quiet pond."},
    {"key": "northern_lights", "number": "29", "name": "Northern Lights", "station": "AUROR", "category": "ambient", "tagline": "Slow aurora curtains above snowy pines and a frozen reflecting lake."},
    {"key": "orbital_observatory", "number": "30", "name": "Orbital Observatory", "station": "ORBIT", "category": "ambient", "tagline": "A quiet observatory dome under a drifting starfield, slow orbits and a ringed planet."},
    {"key": "back_to_2002", "number": "31", "name": "Back to 2002", "station": "2002", "category": "ambient", "tagline": "A warm retro bedroom desk with a glowing CRT, spinning CD, PC tower and city window."},
    {"key": "quiet_sanctuary", "number": "32", "name": "Quiet Sanctuary", "station": "SANCT", "category": "ambient", "tagline": "Stone arches, stained-glass light beams, flickering candles and still rows of pews."},
    {"key": "ocean_sunset", "number": "33", "name": "Ocean Sunset", "station": "OCEAN", "category": "ambient", "tagline": "A slow sun arc over layered ocean waves, sun glitter, clouds and a distant sail."},
]

# Live Television channels (CH 34-37).  They are tunable and appear in the
# guide, but are always excluded from automatic shuffle.  Decoding starts
# only while a live channel is being watched.
LIVE_CHANNELS: List[Dict[str, str]] = [dict(item) for item in LIVE_CHANNEL_META]

# CH 47 Aviation Live: silent authorized still-image camera feeds converted to
# ASCII.  Configurable in aviation.py; excluded from automatic shuffle.
AVIATION_CHANNELS: List[Dict[str, str]] = [dict(item) for item in AVIATION_CHANNEL_META]

# Personal Cinema Network: CH 38 MattFlix Cinema plus Virtual Linear TV
# channels (CH 40-46 and CH 48-52).  CH 47 Aviation Live stays in its original
# place between the two groups.  CH 39 remains reserved.
CINEMA_PRE_AVIATION: List[Dict[str, str]] = [
    dict(item) for item in CINEMA_CHANNELS if int(item.get("number") or 0) < 47
]
CINEMA_POST_AVIATION: List[Dict[str, str]] = [
    dict(item) for item in CINEMA_CHANNELS if int(item.get("number") or 0) > 47
]

# Shuffle is a non-numbered mode.  It never occupies a channel number and is
# never part of automatic shuffle itself.
SHUFFLE_INFO: Dict[str, str] = {
    "key": "shuffle",
    "number": "",
    "station": "SHUF",
    "name": "MattFlix Shuffle",
    "tagline": "A new random scene every 30 to 90 seconds. Never the same show twice.",
}

# CH 00 is VulnWatch.  It is a read-only broadcast during channel surfing and
# manual navigation, and interactive only when selected explicitly in the
# guide.  It is never included in automatic shuffle.
VULNWATCH_INFO: Dict[str, str] = {
    "key": "vulnwatch",
    "number": "0",
    "station": "VULN",
    "name": "VulnWatch",
    "category": "utility",
    "tagline": "Read-only VulnWatch broadcast during surfing. Select CH 00 in the guide for interactive mode.",
}

# Utility channels: in the guide and directly tunable, but never in automatic
# shuffle.  CHANNELS stays the CH 01-CH 18 entertainment and news lineup.
UTILITY_CHANNELS: List[Dict[str, str]] = [
    {"key": "dailybrief", "number": "97", "name": "Daily Briefing Broadcast", "station": "BRF", "tagline": "Mittens and Barometer Bea present today's priorities, appointments, five-day weather and headlines."},
    {"key": "tasks", "number": "98", "name": "Interactive Daily Dashboard", "station": "TASK", "tagline": "Tasks, appointments, verified travel, weather and news in one interactive dashboard."},
    {"key": "customerinfo", "number": "99", "name": "Customer Information Network", "station": "INFO", "tagline": "Mr. Whiskers explains the Spotlight remote, classic guide, modes, battery, QuickLaunch and more in a five-minute offline loop."},
]

# Menu and guide entries: entertainment/news channels, extra channels,
# story channels, utility channels, then the non-numbered shuffle mode.
# Guides can scroll through any number of channels.
MENU_ITEMS: List[Dict[str, str]] = (
    CHANNELS + EXTRA_CHANNELS + STORY_CHANNELS + AMBIENT_CHANNELS + LIVE_CHANNELS
    + CINEMA_PRE_AVIATION + AVIATION_CHANNELS + CINEMA_POST_AVIATION + UTILITY_CHANNELS + [SHUFFLE_INFO]
)

# SCRIPTED_KEYS is the shuffle rotation: entertainment/news only, never
# CH 19, CH 25/26, CH 97-99, never CH 00, never shuffle itself.
SCRIPTED_KEYS: List[str] = [item["key"] for item in CHANNELS]
SHUFFLE_KEYS: List[str] = [item["key"] for item in CHANNELS]
UTILITY_KEYS: List[str] = [item["key"] for item in UTILITY_CHANNELS]
EXTRA_KEYS: List[str] = [item["key"] for item in EXTRA_CHANNELS]
STORY_KEYS: List[str] = [item["key"] for item in STORY_CHANNELS]
AMBIENT_KEYS: List[str] = [item["key"] for item in AMBIENT_CHANNELS]
AMBIENT_ALL_KEYS: List[str] = ["fireplace", "fireplace247"] + AMBIENT_KEYS
LIVE_KEYS: List[str] = [item["key"] for item in LIVE_CHANNELS]
CINEMA_KEYS: List[str] = [item["key"] for item in CINEMA_CHANNELS]
AVIATION_KEYS: List[str] = [item["key"] for item in AVIATION_CHANNELS]
# Every registered, directly tunable channel in guide order.
TUNABLE_CHANNELS: List[Dict[str, str]] = [VULNWATCH_INFO] + CHANNELS + EXTRA_CHANNELS + STORY_CHANNELS + AMBIENT_CHANNELS + LIVE_CHANNELS + CINEMA_PRE_AVIATION + AVIATION_CHANNELS + CINEMA_POST_AVIATION + UTILITY_CHANNELS
TUNABLE_KEYS: List[str] = [item["key"] for item in TUNABLE_CHANNELS]
VULNWATCH_KEYS: List[str] = ["vulnwatch"]
ALL_KEYS: List[str] = TUNABLE_KEYS + ["shuffle"]

# Home/guide category filters.  "ambient" keeps its data-driven category
# attribute; these sets power the other guide categories without changing the
# channel registry order.
GUIDE_CATEGORY_KEYS: Dict[str, List[str]] = {
    "ambient": AMBIENT_ALL_KEYS,
    "live": LIVE_KEYS,
    "movies": CINEMA_KEYS,
    "story": STORY_KEYS,
    "utility": UTILITY_KEYS,
    "aviation": AVIATION_KEYS,
}

_MODULES: Dict[str, str] = {
    "vulnwatch": "channels.vulnwatch",
    "mice": "channels.mice",
    "aquarium": "channels.aquarium",
    "birds": "channels.birds",
    "bugs": "channels.bugs",
    "space": "channels.space",
    "fireplace": "channels.fireplace",
    "laser": "channels.laser",
    "winter": "channels.winter",
    "city": "channels.city",
    "rainforest": "channels.rainforest",
    "deepsea": "channels.deepsea",
    "farm": "channels.farm",
    "maze": "channels.maze",
    "haunted": "channels.haunted",
    "dinosaur": "channels.dinosaur",
    "duckpond": "channels.duckpond",
    "arcade": "channels.arcade",
    "news": "channels.news",
    "dailybrief": "channels.dailybrief",
    "tasks": "channels.tasks",
    "customerinfo": "channels.customer_info",
    "fireplace247": "channels.fireplace247",
    "bible": "channels.bible_stories",
    "classics": "channels.classics",
    "rainy_night": "channels.rainy_night",
    "old_library": "channels.old_library",
    "midnight_express": "channels.ambient_collection",
    "mountain_retreat": "channels.ambient_collection",
    "late_night_cafe": "channels.ambient_collection",
    "lighthouse": "channels.ambient_collection",
    "zen_garden": "channels.ambient_collection",
    "northern_lights": "channels.ambient_collection",
    "orbital_observatory": "channels.ambient_collection",
    "back_to_2002": "channels.ambient_collection",
    "quiet_sanctuary": "channels.ambient_collection",
    "ocean_sunset": "channels.ambient_collection",
    "capitol_live": "channels.live_tv",
    "earth_from_space": "channels.live_tv",
    "wildlife_live": "channels.live_tv",
    "omaha_live": "channels.live_tv",
    "cinema": "channels.cinema",
    "cinema_comedy": "channels.cinema",
    "cinema_scifi": "channels.cinema",
    "cinema_classics": "channels.cinema",
    "cinema_documentary": "channels.cinema",
    "cinema_late_night": "channels.cinema",
    "cinema_series": "channels.cinema",
    "cinema_shorts": "channels.cinema",
    "cinema_action_live": "channels.cinema",
    "cinema_drama": "channels.cinema",
    "cinema_thriller": "channels.cinema",
    "cinema_family": "channels.cinema",
    "cinema_animation": "channels.cinema",
    "aviation_live": "channels.aviation",
}

_ALIASES: Dict[str, str] = {
    "1": "mice", "mouse": "mice", "mice": "mice", "mouse hunt": "mice", "mouse_hunt": "mice", "mouse-hunt": "mice",
    "2": "aquarium", "fish": "aquarium", "tank": "aquarium", "aquarium": "aquarium",
    "fish tank": "aquarium", "fish_tank": "aquarium", "fish-tank": "aquarium", "fishtank": "aquarium",
    "3": "birds", "bird": "birds", "birds": "birds", "bird watch": "birds", "bird_watch": "birds",
    "bird-watch": "birds", "birdwatch": "birds",
    "4": "bugs", "bug": "bugs", "insects": "bugs", "bugs": "bugs", "bug invasion": "bugs",
    "bug_invasion": "bugs", "bug-invasion": "bugs", "buginvasion": "bugs", "garden": "bugs",
    "5": "space", "space": "space", "spacecat": "space", "spacecats": "space",
    "space cats": "space", "space_cats": "space", "space-cats": "space", "cosmos": "space",
    "6": "fireplace", "fire": "fireplace", "fireplace": "fireplace",
    "cozy": "fireplace", "cozy fireplace": "fireplace", "cozy_fireplace": "fireplace",
    "cozy-fireplace": "fireplace", "cabin": "fireplace", "hearth": "fireplace",
    "xmas": "fireplace", "christmas": "fireplace", "santa": "fireplace",
    "christmas fireplace": "fireplace", "christmas_fireplace": "fireplace", "christmas-fireplace": "fireplace",
    "7": "laser", "dot": "laser", "laser": "laser", "laser chase": "laser", "laser_chase": "laser", "laser-chase": "laser",
    "8": "winter", "snow": "winter", "winter": "winter", "winter wonderland": "winter", "winter_wonderland": "winter",
    "9": "city", "cats": "city", "cat": "city", "city": "city", "cat city": "city", "cat_city": "city", "cat-city": "city",
    "10": "rainforest", "rain": "rainforest", "rain forest": "rainforest", "rainforest": "rainforest", "jungle": "rainforest",
    "11": "deepsea", "deep sea": "deepsea", "deep_sea": "deepsea", "deep-sea": "deepsea", "deepsea": "deepsea", "ocean": "deepsea",
    "12": "farm", "farm": "farm", "farm life": "farm", "farm_life": "farm", "farm-life": "farm", "tractor": "farm",
    "13": "maze", "maze": "maze", "mouse maze": "maze", "mouse_maze": "maze", "mouse-maze": "maze",
    "14": "haunted", "haunted": "haunted", "haunted house": "haunted", "haunted_house": "haunted",
    "haunted-house": "haunted", "ghost": "haunted", "spooky": "haunted",
    "15": "dinosaur", "dino": "dinosaur", "dinosaur": "dinosaur", "dinosaur world": "dinosaur",
    "dinosaur_world": "dinosaur", "dinosaur-world": "dinosaur", "dinosaurs": "dinosaur",
    "16": "duckpond", "duck": "duckpond", "ducks": "duckpond", "duck pond": "duckpond",
    "duck_pond": "duckpond", "duck-pond": "duckpond", "duckpond": "duckpond", "pond": "duckpond",
    "17": "arcade", "arcade": "arcade", "catflix arcade": "arcade", "catflix_arcade": "arcade",
    "catflix-arcade": "arcade", "game": "arcade",
    "18": "news", "news": "news", "catflix news": "news", "catflix_news": "news",
    "catflix-news": "news", "catflix news network": "news", "news network": "news", "cfnn": "news",
    "19": "fireplace247", "ch19": "fireplace247", "channel19": "fireplace247",
    "fireplace247": "fireplace247", "fireplace 24/7": "fireplace247", "fireplace_24_7": "fireplace247",
    "fireplace-24-7": "fireplace247", "fireplace247channel": "fireplace247", "24/7": "fireplace247",
    "24-7": "fireplace247", "247": "fireplace247", "fire 24/7": "fireplace247",
    "burning fireplace": "fireplace247", "full screen fireplace": "fireplace247", "flame": "fireplace247",
    "25": "bible", "ch25": "bible", "channel25": "bible", "bible": "bible",
    "bible stories": "bible", "bible_stories": "bible", "bible-stories": "bible",
    "bible stories tv": "bible", "bible_stories_tv": "bible", "bible-stories-tv": "bible",
    "bible tv": "bible", "bibletv": "bible", "scripture": "bible", "scriptures": "bible",
    "26": "classics", "ch26": "classics", "channel26": "classics", "classics": "classics",
    "the classics": "classics", "the_classics": "classics", "the-classics": "classics",
    "classic": "classics", "classic literature": "classics", "plato": "classics",
    "socrates": "classics", "augustine": "classics", "pilgrim": "classics",
    "20": "rainy_night", "ch20": "rainy_night", "rainy night": "rainy_night", "rainynight": "rainy_night", "rainy": "rainy_night",
    "21": "old_library", "ch21": "old_library", "old library": "old_library", "the old library": "old_library", "the_old_library": "old_library", "the-old-library": "old_library", "library": "old_library", "lib": "old_library",
    "22": "midnight_express", "ch22": "midnight_express", "midnight express": "midnight_express", "midnight": "midnight_express", "train": "midnight_express",
    "23": "mountain_retreat", "ch23": "mountain_retreat", "mountain retreat": "mountain_retreat", "mountain": "mountain_retreat",
    "24": "late_night_cafe", "ch24": "late_night_cafe", "late night cafe": "late_night_cafe", "cafe": "late_night_cafe",
    "27": "lighthouse", "ch27": "lighthouse", "lighthouse": "lighthouse",
    "28": "zen_garden", "ch28": "zen_garden", "zen garden": "zen_garden", "zen": "zen_garden",
    "29": "northern_lights", "ch29": "northern_lights", "northern lights": "northern_lights", "aurora": "northern_lights",
    "30": "orbital_observatory", "ch30": "orbital_observatory", "orbital observatory": "orbital_observatory", "orbit": "orbital_observatory", "observatory": "orbital_observatory",
    "31": "back_to_2002", "ch31": "back_to_2002", "back to 2002": "back_to_2002", "2002": "back_to_2002",
    "32": "quiet_sanctuary", "ch32": "quiet_sanctuary", "quiet sanctuary": "quiet_sanctuary", "sanctuary": "quiet_sanctuary",
    "33": "ocean_sunset", "ch33": "ocean_sunset", "ocean sunset": "ocean_sunset", "sunset": "ocean_sunset",
    "34": "capitol_live", "ch34": "capitol_live", "capitol": "capitol_live", "capitol live": "capitol_live", "capitol_live": "capitol_live", "congress": "capitol_live", "house": "capitol_live", "senate": "capitol_live",
    "35": "earth_from_space", "ch35": "earth_from_space", "earth": "earth_from_space", "earth from space": "earth_from_space", "earth_from_space": "earth_from_space", "nasa": "earth_from_space", "iss": "earth_from_space", "space station": "earth_from_space",
    "36": "wildlife_live", "ch36": "wildlife_live", "wildlife": "wildlife_live", "wildlife live": "wildlife_live", "wildlife_live": "wildlife_live", "webcam": "wildlife_live", "osprey": "wildlife_live", "deer feeder": "wildlife_live",
    "37": "omaha_live", "ch37": "omaha_live", "omaha": "omaha_live", "omaha live": "omaha_live", "omaha_live": "omaha_live", "skycam": "omaha_live", "ketv": "omaha_live",
    "38": "cinema", "ch38": "cinema", "channel38": "cinema", "cinema": "cinema",
    "catflix cinema": "cinema", "catflix_cinema": "cinema", "catflix-cinema": "cinema",
    "movies": "cinema", "movie": "cinema", "personal cinema": "cinema",
    "40": "cinema_comedy", "ch40": "cinema_comedy", "channel40": "cinema_comedy",
    "cinema_comedy": "cinema_comedy", "cinema comedy": "cinema_comedy", "comedy": "cinema_comedy",
    "41": "cinema_scifi", "ch41": "cinema_scifi", "channel41": "cinema_scifi",
    "cinema_scifi": "cinema_scifi", "cinema sci-fi": "cinema_scifi", "sci-fi": "cinema_scifi",
    "sci fi": "cinema_scifi", "scifi": "cinema_scifi",
    "42": "cinema_classics", "ch42": "cinema_classics", "channel42": "cinema_classics",
    "cinema_classics": "cinema_classics", "cinema classics": "cinema_classics", "classic movies": "cinema_classics",
    "43": "cinema_documentary", "ch43": "cinema_documentary", "channel43": "cinema_documentary",
    "cinema_documentary": "cinema_documentary", "cinema documentary": "cinema_documentary",
    "documentary": "cinema_documentary", "documentaries": "cinema_documentary",
    "44": "cinema_late_night", "ch44": "cinema_late_night", "channel44": "cinema_late_night",
    "cinema_late_night": "cinema_late_night", "cinema late night": "cinema_late_night", "late night": "cinema_late_night",
    "45": "cinema_series", "ch45": "cinema_series", "channel45": "cinema_series",
    "cinema_series": "cinema_series", "cinema series": "cinema_series", "series": "cinema_series",
    "46": "cinema_shorts", "ch46": "cinema_shorts", "channel46": "cinema_shorts",
    "cinema_shorts": "cinema_shorts", "cinema shorts": "cinema_shorts", "shorts": "cinema_shorts",
    "48": "cinema_action_live", "ch48": "cinema_action_live", "channel48": "cinema_action_live",
    "cinema_action_live": "cinema_action_live", "cinema action": "cinema_action_live", "action": "cinema_action_live",
    "49": "cinema_drama", "ch49": "cinema_drama", "channel49": "cinema_drama",
    "cinema_drama": "cinema_drama", "cinema drama": "cinema_drama", "drama": "cinema_drama",
    "50": "cinema_thriller", "ch50": "cinema_thriller", "channel50": "cinema_thriller",
    "cinema_thriller": "cinema_thriller", "cinema thriller": "cinema_thriller", "thriller": "cinema_thriller",
    "51": "cinema_family", "ch51": "cinema_family", "channel51": "cinema_family",
    "cinema_family": "cinema_family", "cinema family": "cinema_family", "family": "cinema_family",
    "52": "cinema_animation", "ch52": "cinema_animation", "channel52": "cinema_animation",
    "cinema_animation": "cinema_animation", "cinema animation": "cinema_animation", "animation": "cinema_animation",
    "47": "aviation_live", "ch47": "aviation_live", "channel47": "aviation_live",
    "aviation": "aviation_live", "aviation live": "aviation_live", "aviation_live": "aviation_live",
    "aviation-live": "aviation_live", "aviation camera": "aviation_live", "airport": "aviation_live",
    "airport live": "aviation_live", "airport cam": "aviation_live", "airport camera": "aviation_live",
    "flight": "aviation_live", "flights": "aviation_live",
    "97": "dailybrief", "ch97": "dailybrief", "channel97": "dailybrief",
    "dailybrief": "dailybrief", "daily briefing": "dailybrief", "daily_briefing": "dailybrief",
    "daily-briefing": "dailybrief", "daily briefing broadcast": "dailybrief", "briefing": "dailybrief",
    "brief": "dailybrief", "morning briefing": "dailybrief",
    "98": "tasks", "tasks": "tasks", "task": "tasks", "daily tasks": "tasks", "dashboard": "tasks",
    "daily_tasks": "tasks", "daily-tasks": "tasks", "todo": "tasks", "to-do": "tasks",
    "daily dashboard": "tasks", "daily_dashboard": "tasks", "daily-dashboard": "tasks",
    "99": "customerinfo", "ch99": "customerinfo", "channel99": "customerinfo",
    "customerinfo": "customerinfo", "customer info": "customerinfo", "customer_info": "customerinfo",
    "customer-info": "customerinfo", "customer information": "customerinfo",
    "customer information network": "customerinfo", "customer_information_network": "customerinfo",
    "customer-information-network": "customerinfo", "ci": "customerinfo", "cin": "customerinfo",
    "info": "customerinfo", "help": "customerinfo", "whiskers": "customerinfo",
    # CH 00 is VulnWatch; never shuffle.
    "0": "vulnwatch", "00": "vulnwatch", "ch0": "vulnwatch", "channel0": "vulnwatch",
    "vulnwatch": "vulnwatch", "vuln watch": "vulnwatch", "ch00": "vulnwatch",
    # Shuffle is selected by name or by the S key, never by a channel number.
    "shuffle": "shuffle", "random": "shuffle", "mix": "shuffle",
}


def normalize_channel(value: Optional[str]) -> Optional[str]:
    """Return the canonical channel key for a CLI name or alias.

    ``0`` selects CH 00 VulnWatch (read-only broadcast during surfing), never
    shuffle.
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    direct = _ALIASES.get(text)
    if direct is not None:
        return direct
    # Canonical keys are always accepted (for example ``rainy_night``),
    # even when the alias table only lists the human-readable name.
    if text in _MODULES or text in ("shuffle", "vulnwatch"):
        return text
    return None


def disabled_channel_keys() -> Set[str]:
    """Return canonical keys disabled manually via CATFLIX_DISABLED_CHANNELS."""
    raw = os.environ.get("CATFLIX_DISABLED_CHANNELS", "")
    keys: Set[str] = set()
    for token in str(raw).split(","):
        token = token.strip()
        if not token:
            continue
        keys.add(normalize_channel(token) or token.lower())
    return keys


def is_channel_enabled(item: Dict[str, Any], disabled: Optional[Iterable[str]] = None) -> bool:
    """Return False when a registry entry is disabled by flag or environment."""
    if not isinstance(item, dict):
        return False
    key = normalize_channel(str(item.get("key", ""))) or str(item.get("key", "")).lower()
    if str(item.get("disabled", "")).strip().lower() in ("1", "true", "yes", "on"):
        return False
    if str(item.get("enabled", "1")).strip().lower() in ("0", "false", "no", "off"):
        return False
    disabled_set = disabled_channel_keys() if disabled is None else {
        normalize_channel(str(v)) or str(v).lower() for v in disabled
    }
    return key not in disabled_set


def is_channel_registered(item: Dict[str, Any]) -> bool:
    """Return True when the item maps to an actual registered channel module."""
    if not isinstance(item, dict):
        return False
    key = str(item.get("key", "")).strip().lower()
    return key == "vulnwatch" or key in _MODULES


def manual_channel_items() -> List[Dict[str, str]]:
    """Actual enabled registered channels for manual playback navigation.

    CH 00 VulnWatch participates as a read-only broadcast.  Shuffle and
    disabled entries are excluded.  Automatic shuffle eligibility is never
    used here.
    """
    disabled = disabled_channel_keys()
    return [
        item
        for item in guide_items(False)
        if is_channel_registered(item) and is_channel_enabled(item, disabled)
    ]


def manual_channel_keys() -> List[str]:
    return [item["key"] for item in manual_channel_items()]


def channel_info(key: str) -> Dict[str, str]:
    canonical = normalize_channel(key) or key
    if canonical == "shuffle":
        return SHUFFLE_INFO
    if canonical == "vulnwatch":
        return VULNWATCH_INFO
    for info in TUNABLE_CHANNELS:
        if info["key"] == canonical:
            return info
    raise KeyError(key)


def guide_items(vulnwatch: bool = False, category: Optional[str] = None) -> List[Dict[str, str]]:
    """Return guide rows, optionally filtered to one category.

    Supported categories: ambient, live, movies, story, utility and aviation.
    The category filter only narrows the normal guide order; it never invents
    channels or changes shuffle eligibility.
    """
    items: List[Dict[str, str]] = []
    disabled = disabled_channel_keys()
    category_key = str(category or "").strip().lower()
    category_keys = GUIDE_CATEGORY_KEYS.get(category_key)
    if not category_key:
        # CH 00 is always available as a guide row/read-only channel.  The
        # parameter is retained for backwards-compatible callers.
        if is_channel_enabled(VULNWATCH_INFO, disabled):
            items.append(VULNWATCH_INFO)
    for item in CHANNELS + EXTRA_CHANNELS + STORY_CHANNELS + AMBIENT_CHANNELS + LIVE_CHANNELS + CINEMA_PRE_AVIATION + AVIATION_CHANNELS + CINEMA_POST_AVIATION + UTILITY_CHANNELS:
        if not is_channel_enabled(item, disabled):
            continue
        if category_key:
            if category_key == "ambient":
                if str(item.get("category", "")) != "ambient":
                    continue
            elif category_keys is not None:
                if item.get("key") not in category_keys:
                    continue
            else:
                continue
        items.append(item)
    return items


def ambient_channel_items() -> List[Dict[str, str]]:
    """Enabled registered ambient channels in guide order (all 14 when enabled)."""
    disabled = disabled_channel_keys()
    return [
        item
        for item in guide_items(False, category="ambient")
        if is_channel_registered(item) and is_channel_enabled(item, disabled)
    ]


def ambient_channel_keys() -> List[str]:
    return [item["key"] for item in ambient_channel_items()]


def create_channel(
    key: str,
    width: int,
    height: int,
    ascii_only: bool = False,
    rng: Optional[random.Random] = None,
    ui_visible: bool = True,
    news_service: Any = None,
    vulnwatch_feed: Any = None,
    vulnwatch_status: str = "",
    cinema_service: Any = None,
) -> Any:
    """Create one of the scripted scene channels (accepts names and aliases)."""
    key = normalize_channel(key) or key
    if key not in _MODULES:
        raise KeyError(f"Unknown scene channel: {key!r}")
    module = importlib.import_module(_MODULES[key])
    if key == "vulnwatch":
        return module.create(
            width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible,
            vulnwatch_feed=vulnwatch_feed, vulnwatch_status=vulnwatch_status,
        )
    if key == "news":
        return module.create(
            width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible,
            news_service=news_service,
        )
    if key in AMBIENT_KEYS and _MODULES.get(key) == "channels.ambient_collection":
        return module.create(key, width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)
    if key in LIVE_KEYS or key in AVIATION_KEYS:
        return module.create(key, width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)
    if key in CINEMA_KEYS:
        return module.create(
            key, width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible,
            service=cinema_service,
        )
    return module.create(width, height, ascii_only=ascii_only, rng=rng, ui_visible=ui_visible)
