"""
The projects of the demo server, as data.

scripts/populate_demo_data.py builds each of these from scratch every night.
The projects are made up: the names, the people and the sites belong to no
organisation, and the areas are only rough shapes on the map. The photos are
real camera trap photos from public data sets (scripts/demo_photos.py).

Three projects, each with another model, so a visitor sees that a project
picks the model of its region:

- the Netherlands with DeepFaune
- Australia with the model of the Australian Wildlife Conservancy
- South Africa with SpeciesNet and a label list of its own

A species is a label the project's model gives, spelled as the model spells
it. tests/api/test_demo_projects.py checks that.
"""
from dataclasses import dataclass
from typing import Optional

from demo_photos import AU_PHOTOS, NL_PHOTOS, ZA_PHOTOS

# The key in `photos` for photos without an animal. A person, a vehicle and
# an empty image are shown on one of these.
EMPTY_SCENE = "empty"


@dataclass(frozen=True)
class DemoProject:
    key: str            # short and unique: the folder of its photos, the start of its camera ids
    name: str
    description: str
    boundary: list      # the area as (lon, lat) points, closed
    model: str          # an id of shared/classification_models.py
    cameras: int        # one of them stays in stock
    days: int           # how far back the data goes
    images_per_camera_per_day: float
    southern: bool      # south of the equator, where July is winter
    temperature: tuple  # (mean, swing) over the year in degrees Celsius
    # label -> weight (share of the animal photos, together 1), activity (a key
    # of ACTIVITY_PATTERNS), zone (where in the area it is seen most: north,
    # south_east, central_west, edges or everywhere), and optionally seasons
    # ({season: multiplier}), confidence ((low, high) of the model) and group
    # ("small" or "large" for animals that are seen together).
    species: dict
    photos: dict        # label -> [{url, source, bbox}], and EMPTY_SCENE -> [{url, source}]
    confusion: dict     # label -> the label a person sometimes corrects it to
    site_names: list    # at least twice the number of cameras
    habitats: dict      # zone -> habitat of a site there
    threshold_overrides: dict   # label -> its own classification threshold
    alert_species: list         # the species the project cares most about
    reminders: list     # (days from today, message)
    # Service work, with the actions of services/api/routers/service.py. The
    # notes may make a visitor smile: field work is like this.
    visits: list        # done: (days ago, [actions], note)
    tasks: list         # still open: (due in days, [actions], note), negative is overdue
    bulk_filename: str  # the name of the SD card upload that is shown as done
    taxonomy: Optional[dict] = None  # SpeciesNet only: latin name -> label


NETHERLANDS = DemoProject(
    key="nl",
    name="Veluwe wildlife monitoring",
    description=(
        "Example project with made-up data. Camera traps in forest, heathland "
        "and sand drifts on the Veluwe in the Netherlands, following large "
        "mammals and the return of the wolf."
    ),
    boundary=[
        (5.720, 52.235), (5.770, 52.245), (5.825, 52.240), (5.860, 52.222),
        (5.868, 52.195), (5.850, 52.172), (5.805, 52.160), (5.755, 52.163),
        (5.722, 52.180), (5.708, 52.208), (5.720, 52.235),
    ],
    model="EUR-DF-v1-4",
    cameras=20,
    days=730,
    images_per_camera_per_day=0.45,
    southern=False,
    temperature=(10, 10),
    species={
        "roe_deer":    {"weight": 0.25,  "activity": "crepuscular", "zone": "everywhere",   "confidence": (0.75, 0.95), "group": "small"},
        "fox":         {"weight": 0.15,  "activity": "nocturnal",   "zone": "edges",        "confidence": (0.70, 0.94)},
        "wild_boar":   {"weight": 0.14,  "activity": "crepuscular", "zone": "south_east",   "confidence": (0.72, 0.95), "group": "large", "seasons": {"autumn": 1.5}},
        "red_deer":    {"weight": 0.12,  "activity": "crepuscular", "zone": "north",        "confidence": (0.73, 0.94), "group": "small", "seasons": {"autumn": 1.6}},
        "lagomorph":   {"weight": 0.08,  "activity": "diurnal",     "zone": "everywhere",   "confidence": (0.65, 0.91), "seasons": {"spring": 1.4}},
        "fallow_deer": {"weight": 0.06,  "activity": "crepuscular", "zone": "everywhere",   "confidence": (0.68, 0.93), "group": "small", "seasons": {"autumn": 1.5}},
        "mouflon":     {"weight": 0.05,  "activity": "crepuscular", "zone": "central_west", "confidence": (0.60, 0.90), "group": "small"},
        "bird":        {"weight": 0.05,  "activity": "diurnal",     "zone": "everywhere",   "confidence": (0.55, 0.88), "seasons": {"spring": 1.3, "summer": 1.5}},
        "mustelid":    {"weight": 0.04,  "activity": "nocturnal",   "zone": "everywhere",   "confidence": (0.58, 0.89)},
        "wolf":        {"weight": 0.015, "activity": "nocturnal",   "zone": "north",        "confidence": (0.55, 0.88), "seasons": {"winter": 1.2}},
        "hedgehog":    {"weight": 0.015, "activity": "nocturnal",   "zone": "everywhere",   "confidence": (0.60, 0.89), "seasons": {"summer": 1.3}},
        "squirrel":    {"weight": 0.015, "activity": "diurnal",     "zone": "everywhere",   "confidence": (0.62, 0.90)},
        "cat":         {"weight": 0.01,  "activity": "all_hours",   "zone": "edges",        "confidence": (0.60, 0.90)},
        "dog":         {"weight": 0.005, "activity": "day_visitor", "zone": "edges",        "confidence": (0.65, 0.91), "seasons": {"summer": 1.5}},
    },
    photos=NL_PHOTOS,
    # The deer, which really look alike.
    confusion={
        "roe_deer": "red_deer", "red_deer": "roe_deer",
        "fallow_deer": "mouflon", "mouflon": "fallow_deer",
    },
    site_names=[
        "Kootwijkerzand", "Stroese Zand", "Caitwickerzand", "Drieseberg", "Meervelderbos",
        "Uddelermeer", "Solse Gat", "Het Hol", "Bleek Meer", "Gerritsfles", "Radioweg",
        "Harskampse Zand", "Garderense Veld", "Putterheide", "Speulderbos", "Sprielderbos",
        "Hulshorsterzand", "Leuvenumse Bos", "Ermelose Heide", "Stakenberg", "Vierhouterbos",
        "Gortelse Bos", "Hoog Soeren", "Assel", "Echoput", "Aardmansberg", "Loenermark",
        "Tonnenberg", "Vossenheuvel", "Reeënkamp", "Beukenlaan", "Heideveld", "Schaapsdrift",
        "Galgenberg", "Wildkansel", "Stille Zandweg", "Boswachterspad", "Zandverstuiving",
        "Schaapskooi", "Doornberg", "Kievitsdel", "Zilvervennen", "Goudsberg", "Vijverberg",
    ],
    habitats={
        "north": "Forest",
        "south_east": "Mixed woodland",
        "central_west": "Heathland",
        "edges": "Forest edge",
        "everywhere": "Sand drift",
    },
    threshold_overrides={"wolf": 0.4, "bird": 0.6},
    alert_species=["wolf", "wild_boar"],
    reminders=[
        (6, "Swap SD cards and check batteries on the northern cameras."),
        (19, "Quarterly export for the province biodiversity report."),
        (-12, "Replace the SIM that expired on the camera at the sand drift."),
    ],
    bulk_filename="SD-card-northern-cameras.zip",
    visits=[
        (3, ["angle_adjustment"], "A wild boar used the pole as a scratching post again. The camera was filming the sky. Straightened it."),
        (9, ["cleaning"], "A spider built its web right over the lens. Evicted, politely."),
        (16, ["sd_card_swap", "battery_change"], "Card was full. 412 photos of one fern waving in the wind."),
        (24, ["vegetation_clearing"], "The bracken grew faster than we walk. Cleared two metres in front of the camera."),
        (37, ["repair"], "Ants moved into the housing. They did not pay rent, so they had to go."),
        (52, ["inspection"], "All fine. A roe deer watched the whole inspection and looked unimpressed."),
        (71, ["battery_change"], "Batteries empty after a cold week. The camera itself was still in a good mood."),
    ],
    tasks=[
        (4, ["cleaning"], "A red deer stag keeps licking the lens. Clean it, and good luck."),
        (9, ["vegetation_clearing"], "The grass is winning. Bring the shears."),
        (-2, ["sd_card_swap"], "Card nearly full, mostly of one very photogenic squirrel."),
        (14, ["inspection"], "The wolf walked past twice and the camera looked the other way. Check the angle."),
        (21, ["battery_change"], "Swap the batteries before the frost does it for us."),
    ],
)


AUSTRALIA = DemoProject(
    key="au",
    name="Paperbark predator survey",
    description=(
        "Example project with made-up data. Camera traps on sand tracks and "
        "in coastal forest in New South Wales, Australia, following dingoes, "
        "foxes and the native animals they hunt."
    ),
    boundary=[
        (152.280, -32.400), (152.360, -32.390), (152.430, -32.420), (152.450, -32.480),
        (152.410, -32.530), (152.330, -32.540), (152.270, -32.500), (152.260, -32.440),
        (152.280, -32.400),
    ],
    model="AWC135-AWC-v1",
    cameras=9,
    days=365,
    images_per_camera_per_day=0.6,
    southern=True,
    temperature=(18, 6),
    species={
        "dingo":               {"weight": 0.30, "activity": "crepuscular", "zone": "everywhere",   "confidence": (0.75, 0.96), "group": "small"},
        "red_fox":             {"weight": 0.22, "activity": "nocturnal",   "zone": "edges",        "confidence": (0.72, 0.95)},
        "brushtail_possum_sp": {"weight": 0.22, "activity": "nocturnal",   "zone": "north",        "confidence": (0.70, 0.94)},
        "lace_goanna":         {"weight": 0.16, "activity": "diurnal",     "zone": "south_east",   "confidence": (0.68, 0.93), "seasons": {"summer": 1.8, "winter": 0.3}},
        "quoll_sp":            {"weight": 0.10, "activity": "nocturnal",   "zone": "central_west", "confidence": (0.60, 0.90)},
    },
    photos=AU_PHOTOS,
    # The two wild dogs at night.
    confusion={"dingo": "red_fox", "red_fox": "dingo"},
    site_names=[
        "Paperbark Swamp", "Banksia Track", "Mungo Track", "Dune Crest", "Tea Tree Gully",
        "Blackbutt Ridge", "Fire Trail 4", "Old Mill Road", "Cabbage Palm Creek", "Heath Flat",
        "Scribbly Gum Rise", "Lake Edge", "Sand Track North", "Sand Track South", "Melaleuca Bend",
        "Grass Tree Hill", "Back Beach Dune", "Bloodwood Saddle", "Ferny Creek", "Wallum Plain",
    ],
    habitats={
        "north": "Wet sclerophyll forest",
        "south_east": "Dry sclerophyll forest",
        "central_west": "Paperbark swamp",
        "edges": "Coastal heath",
        "everywhere": "Dune woodland",
    },
    threshold_overrides={"quoll_sp": 0.4},
    alert_species=["dingo", "quoll_sp"],
    reminders=[
        (5, "Swap the batteries on the dune cameras before the long weekend."),
        (23, "Send the quoll records of this quarter to the parks office."),
        (-10, "Move the camera at the swamp to higher ground before the wet months."),
    ],
    bulk_filename="SD-card-dune-cameras.zip",
    visits=[
        (2, ["angle_adjustment"], "A goanna sunbathes on top of the housing and pushes it down. Pointed it back at the track."),
        (8, ["repair"], "A possum chewed through the strap. Replaced it with wire, which tastes worse."),
        (15, ["other"], "A dingo pup ran off with the bait tube. Again. New tube, tied down this time."),
        (27, ["cleaning"], "Salt spray on the lens. Every photo looked like a dream sequence."),
        (41, ["sd_card_swap"], "Card swapped. 300 photos of a bush turkey rearranging the leaf litter."),
        (63, ["inspection"], "All fine. Checked the housing for spiders before opening it, as one does here."),
    ],
    tasks=[
        (3, ["repair"], "Cockatoos took an interest in the antenna. What is left of it needs replacing."),
        (7, ["vegetation_clearing"], "The banksia has grown into the frame and is now the star of every photo."),
        (-3, ["battery_change"], "Batteries low. The goanna is not helping by lying on the solar panel."),
        (18, ["angle_adjustment"], "We only see dingo ears. Lower the camera a little."),
    ],
)


SOUTH_AFRICA = DemoProject(
    key="za",
    name="Mopane Ridge reserve",
    description=(
        "Example project with made-up data. Camera traps at waterholes and "
        "game paths of a bushveld reserve in Limpopo, South Africa, following "
        "predators and the large herbivores."
    ),
    boundary=[
        (30.850, -24.330), (30.930, -24.320), (31.000, -24.345), (31.020, -24.400),
        (30.990, -24.460), (30.920, -24.480), (30.855, -24.455), (30.830, -24.395),
        (30.850, -24.330),
    ],
    model="SPECIESNET-v4-0-1-A-v1",
    cameras=9,
    days=365,
    images_per_camera_per_day=0.65,
    southern=True,
    temperature=(22, 6),
    species={
        "impala":              {"weight": 0.22,  "activity": "diurnal",     "zone": "everywhere",   "confidence": (0.78, 0.97), "group": "large"},
        "plains zebra":        {"weight": 0.13,  "activity": "diurnal",     "zone": "south_east",   "confidence": (0.80, 0.98), "group": "small"},
        "blue wildebeest":     {"weight": 0.10,  "activity": "diurnal",     "zone": "south_east",   "confidence": (0.75, 0.96), "group": "small"},
        "greater kudu":        {"weight": 0.09,  "activity": "crepuscular", "zone": "north",        "confidence": (0.72, 0.95), "group": "small"},
        "common warthog":      {"weight": 0.09,  "activity": "diurnal",     "zone": "everywhere",   "confidence": (0.74, 0.96), "group": "small"},
        "african elephant":    {"weight": 0.08,  "activity": "all_hours",   "zone": "central_west", "confidence": (0.82, 0.98), "group": "small", "seasons": {"winter": 1.4}},
        "giraffe":             {"weight": 0.07,  "activity": "diurnal",     "zone": "north",        "confidence": (0.82, 0.98), "group": "small"},
        "chacma baboon":       {"weight": 0.07,  "activity": "diurnal",     "zone": "edges",        "confidence": (0.70, 0.94), "group": "large"},
        "spotted hyaena":      {"weight": 0.05,  "activity": "nocturnal",   "zone": "everywhere",   "confidence": (0.70, 0.94)},
        "black-backed jackal": {"weight": 0.04,  "activity": "nocturnal",   "zone": "edges",        "confidence": (0.65, 0.92)},
        "lion":                {"weight": 0.035, "activity": "nocturnal",   "zone": "central_west", "confidence": (0.72, 0.95), "group": "small"},
        "leopard":             {"weight": 0.025, "activity": "nocturnal",   "zone": "north",        "confidence": (0.62, 0.92)},
    },
    photos=ZA_PHOTOS,
    # Antelope at night, and the two spotted hunters.
    confusion={
        "impala": "greater kudu", "greater kudu": "impala",
        "leopard": "spotted hyaena", "spotted hyaena": "leopard",
    },
    site_names=[
        "Marula Pan", "Leadwood Crossing", "Mopane Ridge", "Baobab Hill", "Jackalberry Drift",
        "Knobthorn Dam", "Tamboti Bend", "Sandveld Pan", "Koppie Lookout", "Fever Tree Pan",
        "Dry Riverbed", "Buffalo Thorn", "Sycamore Fig", "Red Bushwillow", "Old Cattle Kraal",
        "North Boundary Road", "Rocky Outcrop", "Reedbed", "Termite Mound", "Hippo Pool",
    ],
    habitats={
        "north": "Mopane woodland",
        "south_east": "Open savanna",
        "central_west": "Riverine forest",
        "edges": "Thornveld",
        "everywhere": "Mixed bushveld",
    },
    threshold_overrides={"leopard": 0.4, "lion": 0.4},
    alert_species=["lion", "leopard", "african elephant"],
    reminders=[
        (4, "Check the camera at the waterhole, elephants pushed the pole last month."),
        (21, "Send the predator sightings of this quarter to the reserve manager."),
        (-9, "Clear the grass in front of the cameras before the rains."),
    ],
    bulk_filename="SD-card-waterhole.zip",
    visits=[
        (2, ["repair"], "An elephant used the pole as a toothpick. New pole, a thicker one."),
        (7, ["other"], "Baboons opened the housing and took the batteries. Closed it with a padlock now."),
        (13, ["sd_card_swap"], "A lion slept in front of the camera for six hours. 300 photos of one ear."),
        (22, ["angle_adjustment"], "A warthog dug a hole under the pole and the camera leaned over. Filled the hole."),
        (36, ["cleaning"], "Dust everywhere after the herd passed. Cleaned the lens and my glasses."),
        (58, ["inspection"], "All fine. Waited twenty minutes in the car for a giraffe to finish looking at the camera."),
    ],
    tasks=[
        (2, ["repair"], "A hyaena chewed the strap. The camera is fine, the strap is not."),
        (6, ["cleaning"], "Someone large rubbed against the lens. Mud, we hope."),
        (-1, ["vegetation_clearing"], "Grass in front of the waterhole camera is taller than the impala."),
        (12, ["inspection"], "Check the padlock. The baboons have been watching how it works."),
        (25, ["battery_change"], "Swap the batteries before the rains make the road a river."),
    ],
    # The label list of the project. SpeciesNet answers with a species or with
    # a group above it, and the first row that fits gives the label, so the
    # three classes at the end catch every animal that is not in the list.
    taxonomy={
        "aepyceros melampus": "impala",
        "equus quagga": "plains zebra",
        "connochaetes taurinus": "blue wildebeest",
        "tragelaphus strepsiceros": "greater kudu",
        "phacochoerus africanus": "common warthog",
        "loxodonta africana": "african elephant",
        "giraffa camelopardalis": "giraffe",
        "papio ursinus": "chacma baboon",
        "crocuta crocuta": "spotted hyaena",
        "canis mesomelas": "black-backed jackal",
        "panthera leo": "lion",
        "panthera pardus": "leopard",
        "mammalia": "other mammal",
        "aves": "bird",
        "reptilia": "reptile",
    },
)


DEMO_PROJECTS = [NETHERLANDS, AUSTRALIA, SOUTH_AFRICA]
