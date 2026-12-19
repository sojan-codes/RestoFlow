"""The fictional restaurants of the seed_demo command. Any likeness to a real one is chance.

A dish is (name, description, price, picture, choices). Pictures are files in demo_images,
all in the public domain (CC0). Their sources are in demo_images/CREDITS.md.
"""

CHOICES = {
    "momo": ("Style", 1, 1, [("Steamed", 0), ("Fried", 30), ("Jhol, in soup", 50)]),
    "dal": ("Add", 0, 3, [("Chicken curry", 180), ("Mutton curry", 280), ("Extra ghee", 40)]),
    "lassi": ("Taste", 1, 1, [("Sweet", 0), ("Salted", 0), ("Mango", 40)]),
    "size": ("Size", 1, 1, [("Regular", 0), ("Large", 250)]),
    "toppings": (
        "Extra toppings",
        0,
        4,
        [("Mushrooms", 60), ("Olives", 70), ("Extra cheese", 120)],
    ),
    "heat": ("How hot", 1, 1, [("Mild", 0), ("Medium", 0), ("Nepali hot", 0)]),
    "milk": ("Milk", 1, 1, [("Cow", 0), ("Oat", 60), ("Soy", 50)]),
    "side": ("Side", 1, 1, [("Fries", 0), ("Salad", 0), ("Sweet potato fries", 60)]),
}

MOMO = [
    ("Buff momo", "Ten pieces with tomato and sesame achar", 180, "momo-buff", ["momo"]),
    ("Chicken momo", "Ten pieces with tomato and sesame achar", 200, "momo-chicken", ["momo"]),
    ("Vegetable momo", "Cabbage, carrot and paneer", 160, "momo-veg", ["momo"]),
]
DRINKS = [
    ("Masala tea", "Milk tea with ginger and cardamom", 60, "", []),
    ("Lassi", "Yogurt drink, made to order", 140, "", ["lassi"]),
    ("Fresh lime soda", "With mint", 120, "lime-soda", []),
]

RESTAURANTS = [
    {
        "slug": "himal-kitchen",
        "name": "Himal Kitchen",
        "city": "Kathmandu",
        "cuisines": ["newari", "thakali", "momo"],
        "cover": "thakali-set",
        "description": (
            "Food from the hills around the valley, cooked slowly and served in brass. "
            "Upstairs there is a terrace with a view of the old town."
        ),
        "branches": [
            ("Thamel", "Chaksibari Marg, Thamel, Kathmandu", 27.71540, 85.31230, True),
            ("Patan", "Mangal Bazaar, Lalitpur", 27.67270, 85.32530, False),
        ],
        "menu": {
            "Starters": [
                ("Aloo sadeko", "Spiced potato salad with mustard oil", 160, "", []),
                ("Chicken choila", "Grilled and marinated the Newari way", 320, "choila", ["heat"]),
                ("Bhatmas sadeko", "Roasted soybeans with ginger and chilli", 140, "bhatmas", []),
            ],
            "Momo": MOMO,
            "Mains": [
                ("Dal bhat", "Rice, lentils, vegetables, pickle, papad", 350, "dal-bhat", ["dal"]),
                ("Thakali set", "Mutton curry, gundruk and ghee", 620, "thakali-set", []),
                ("Chicken chow mein", "Wok-fried noodles with vegetables", 260, "chow-mein", []),
                ("Thukpa", "Noodle soup from the mountains", 280, "thukpa", ["heat"]),
            ],
            "Sweets": [
                ("Sel roti", "Two rings of sweet rice bread", 120, "", []),
                ("Juju dhau", "King curd from Bhaktapur, in a clay bowl", 150, "", []),
            ],
            "Drinks": DRINKS,
        },
    },
    {
        "slug": "momo-ghar",
        "name": "Momo Ghar",
        "city": "Kathmandu",
        "cuisines": ["momo", "tibetan", "nepali"],
        "cover": "momo-buff",
        "description": "Only momo, folded by hand all day. Nine kinds, one secret achar.",
        "branches": [("Boudha", "Boudha Road, Kathmandu", 27.72150, 85.36200, True)],
        "menu": {
            "Momo": [
                *MOMO,
                ("Jhol momo", "In warm sesame and tomato soup", 240, "momo-jhol", []),
                ("Kothey momo", "Steamed, then fried on one side", 230, "momo-kothey", []),
                ("Chilli momo", "Tossed with peppers and chilli", 260, "momo-chilli", ["heat"]),
            ],
            "Soup": [("Thukpa", "Hand-pulled noodles, vegetables", 250, "thukpa", ["heat"])],
            "Drinks": DRINKS,
        },
    },
    {
        "slug": "lakeside-oven",
        "name": "Lakeside Oven",
        "city": "Pokhara",
        "cuisines": ["pizza", "italian"],
        "cover": "pizza-two",
        "description": "Wood-fired pizza by the lake. The dough rests for two days.",
        "branches": [("Lakeside", "Baidam Road, Lakeside, Pokhara", 28.20960, 83.95570, True)],
        "menu": {
            "Pizza": [
                (
                    "Margherita",
                    "Tomato, mozzarella, basil",
                    650,
                    "pizza-margherita",
                    ["size", "toppings"],
                ),
                ("Napoli", "Tomato, anchovies, capers", 780, "pizza-napoli", ["size", "toppings"]),
                (
                    "Garden",
                    "Peppers, olives, onions, corn",
                    720,
                    "pizza-garden",
                    ["size", "toppings"],
                ),
                ("Prosciutto", "Ham and fresh mozzarella", 890, "pizza-ham", ["size"]),
            ],
            "Pasta": [("Penne in white sauce", "Cream, pepper, parmesan", 520, "pasta", [])],
            "Drinks": [
                ("Mint lemonade", "With fresh mint", 180, "lemonade", []),
                ("Green cooler", "Cucumber, lime and mint", 220, "green-drink", []),
            ],
        },
    },
    {
        "slug": "masala-darbar",
        "name": "Masala Darbar",
        "city": "Kathmandu",
        "cuisines": ["indian", "barbecue", "vegetarian"],
        "cover": "thali",
        "description": "Curries from the north of India and bread straight from the tandoor.",
        "branches": [("Durbar Marg", "Durbar Marg, Kathmandu", 27.71200, 85.31790, True)],
        "menu": {
            "From the tandoor": [
                ("Tandoori chicken", "Half a chicken, lemon, onion", 560, "tandoori", ["heat"]),
                ("Mixed grill", "For two, with mint chutney", 1250, "mixed-grill", []),
                ("Garlic naan", "With coriander and butter", 120, "naan", []),
            ],
            "Curries": [
                ("Paneer makhani", "Cottage cheese in tomato cream", 420, "paneer", ["heat"]),
                ("Butter chicken", "Mild, with fenugreek", 520, "butter-curry", ["heat"]),
                ("Mutton bhuna", "Cooked until almost dry", 680, "mutton", ["heat"]),
            ],
            "Rice and plates": [
                ("House thali", "A little of everything", 640, "thali", []),
                ("Chicken biryani", "With raita", 480, "biryani", []),
            ],
            "Snacks": [("Samosa", "Two, with tamarind chutney", 110, "samosa", [])],
        },
    },
    {
        "slug": "courtyard-coffee",
        "name": "Courtyard Coffee",
        "city": "Lalitpur",
        "cuisines": ["cafe", "bakery", "desserts"],
        "cover": "garden",
        "description": "Beans from Ilam and Gulmi, roasted here. Quiet tables under green vines.",
        "branches": [("Jhamsikhel", "Jhamsikhel Road, Lalitpur", 27.67780, 85.31060, True)],
        "menu": {
            "Coffee": [
                ("Flat white", "Two shots, silky milk", 260, "flat-white", ["milk"]),
                ("Americano", "Black and simple", 180, "americano", []),
                ("Iced mocha", "With chocolate and cream", 340, "iced-mocha", ["milk"]),
            ],
            "Bakery": [
                ("Butter croissant", "Baked at seven every morning", 190, "croissant", []),
                ("Carrot cake", "With cream cheese", 320, "carrot-cake", []),
                ("French toast", "Berries, ice cream, an orchid", 460, "french-toast", []),
            ],
            "Lunch": [
                ("Grilled cheese sandwich", "Three cheeses, tomato", 380, "sandwich", []),
                ("Green bowl", "Chickpeas, avocado, seeds", 450, "green-bowl", []),
            ],
        },
    },
    {
        "slug": "sakura-corner",
        "name": "Sakura Corner",
        "city": "Kathmandu",
        "cuisines": ["japanese", "seafood"],
        "cover": "sushi-long",
        "description": "A small counter with twelve seats. Ramen at lunch, sushi until late.",
        "branches": [("Lazimpat", "Lazimpat, Kathmandu", 27.72160, 85.32070, True)],
        "menu": {
            "Sushi": [
                ("Cucumber roll", "Eight pieces", 420, "sushi-cucumber", []),
                ("House roll", "Salmon, avocado, spicy mayo", 780, "sushi-long", []),
                ("Two boards", "Twelve pieces to share", 1150, "sushi-boards", []),
            ],
            "Ramen": [
                ("Shio ramen", "Clear broth, egg, bamboo", 560, "ramen", []),
                ("Spicy miso ramen", "Red broth, egg, sesame", 620, "ramen-spicy", ["heat"]),
            ],
        },
    },
    {
        "slug": "burger-bhatti",
        "name": "Burger Bhatti",
        "city": "Pokhara",
        "cuisines": ["burgers", "barbecue"],
        "cover": "sliders",
        "description": "Charcoal, good bread and nothing complicated.",
        "branches": [("Hallan Chowk", "Hallan Chowk, Pokhara", 28.21340, 83.95850, False)],
        "menu": {
            "Burgers": [
                ("Bhatti burger", "Buffalo, onion jam, cheese", 480, "burger", ["side"]),
                ("Slider plate", "Three small burgers, wings, dips", 890, "sliders", []),
            ],
            "Plates": [
                ("Chilli wings", "With blue cheese dip", 420, "momo-chilli", ["heat"]),
                ("Grilled chicken plate", "Salad and lemon", 540, "choila", ["side"]),
            ],
            "Drinks": DRINKS[2:],
        },
    },
    {
        "slug": "jomsom-bhanchha",
        "name": "Jomsom Bhanchha",
        "city": "Pokhara",
        "cuisines": ["thakali", "nepali"],
        "cover": "dal-bhat",
        "description": "Thakali cooking from Mustang. Refills are part of the price.",
        "branches": [("Chipledhunga", "Chipledhunga, Pokhara", 28.22390, 83.98680, True)],
        "menu": {
            "Sets": [
                ("Vegetable set", "With gundruk and ghee", 390, "dal-bhat", ["dal"]),
                ("Mutton set", "Slow-cooked mutton", 640, "thakali-set", []),
            ],
            "Snacks": [
                ("Kanchemba", "Buckwheat fries with timur", 180, "", []),
                ("Sukuti sadeko", "Dried buffalo with onion", 340, "bhatmas", ["heat"]),
            ],
            "Drinks": DRINKS[:2],
        },
    },
]

PEOPLE = {
    "Platform Owner": ("platform@demo.test", "Pema Platform"),
    "Owner": ("owner@demo.test", "Asha Owner"),
    "Manager": ("manager@demo.test", "Milan Manager"),
    "Waiter": ("waiter@demo.test", "Wangmo Waiter"),
    "Cashier": ("cashier@demo.test", "Chandra Cashier"),
    "Chef": ("chef@demo.test", "Karma Chef"),
    "Receptionist": ("reception@demo.test", "Rina Reception"),
    "Customer": ("customer@demo.test", "Kiran Customer"),
    "Owner of others": ("partner@demo.test", "Prakash Partner"),
}

# Only for the first restaurant. (name, unit, on the shelf, warn at, price per unit)
INGREDIENTS = [
    ("Flour", "kg", 38, 10, 95),
    ("Chicken", "kg", 14, 5, 480),
    ("Buffalo mince", "kg", 11, 4, 620),
    ("Mutton", "kg", 3, 4, 1350),
    ("Rice", "kg", 60, 15, 130),
    ("Lentils", "kg", 22, 6, 210),
    ("Noodles", "kg", 9, 3, 160),
    ("Cooking oil", "l", 18, 5, 290),
    ("Milk", "l", 12, 6, 110),
    ("Yogurt", "kg", 7, 2, 180),
    ("Limes", "piece", 85, 20, 8),
]
# Dish: {ingredient: amount for one portion}
RECIPES = {
    "Buff momo": {"Flour": 0.12, "Buffalo mince": 0.13},
    "Chicken momo": {"Flour": 0.12, "Chicken": 0.13},
    "Vegetable momo": {"Flour": 0.12},
    "Chicken choila": {"Chicken": 0.2, "Cooking oil": 0.02},
    "Dal bhat": {"Rice": 0.2, "Lentils": 0.08},
    "Thakali set": {"Rice": 0.2, "Lentils": 0.06, "Mutton": 0.18},
    "Chicken chow mein": {"Noodles": 0.15, "Chicken": 0.08, "Cooking oil": 0.03},
    "Thukpa": {"Noodles": 0.12},
    "Masala tea": {"Milk": 0.15},
    "Lassi": {"Yogurt": 0.2},
    "Fresh lime soda": {"Limes": 1},
}
SUPPLIERS = [
    ("Kalimati Wholesale", "Vegetables, rice and lentils", "+977 1 5550101"),
    ("Valley Meats", "Every morning before seven", "+977 1 5550102"),
]
# (category, amount, days ago, note, out of the till)
EXPENSES = [
    ("rent", 85000, 17, "December", False),
    ("utilities", 14200, 12, "Electricity", False),
    ("repairs", 3600, 6, "Tap in the kitchen", True),
    ("supplies", 2150, 3, "Napkins and candles", True),
    ("marketing", 5000, 2, "Flyers for the terrace", False),
]
TASKS = [
    ("Polish the glasses", "Waiter"),
    ("Call the gas supplier", "Manager"),
    ("Water the plants on the terrace", None),
]
SALARIES = {
    "Manager": 48000,
    "Chef": 42000,
    "Cashier": 28000,
    "Receptionist": 26000,
    "Waiter": 24000,
}
GUESTS = [
    "Sarita Gurung",
    "Bikash Thapa",
    "Nisha Maharjan",
    "Roshan Karki",
    "Anjali Rai",
    "Deepak Lama",
    "Maya Tamang",
    "Suresh Adhikari",
    "Priya Shrestha",
    "Tenzin Dolma",
    "Arjun Basnet",
    "Laxmi Poudel",
]
# (rating, text, the restaurant's reply), the best first.
REVIEWS = [
    (5, "Best meal we have had in months. Everything came hot and at the same time.", ""),
    (5, "Ordering from the table was so easy, and the food was at ours in fifteen minutes.", ""),
    (
        5,
        "Warm people, honest prices and generous portions. We will be back.",
        "Thank you! See you.",
    ),
    (5, "My parents are hard to please, and they asked when we go again.", ""),
    (5, "", ""),
    (4, "Very good food. It gets loud in the evening, so come early if you want to talk.", ""),
    (4, "Fresh and well spiced. The tea afterwards was lovely.", "Thank you for coming!"),
    (4, "Good value for lunch. Service was quick even though it was full.", ""),
    (4, "", ""),
    (
        3,
        "The food was fine, but we waited almost forty minutes.",
        "We are sorry. We have added a cook in the evening.",
    ),
    (3, "Nice place, though my dish was a little too salty.", ""),
    (2, "They had run out of two of the dishes we wanted.", "We now mark sold-out dishes at once."),
    (2, "The table next to the door was cold. The food was all right.", ""),
]
COMPLAINTS = [
    ("We were charged for two lassis but only had one. Could you please check?", "open", ""),
    (
        "One of our dishes never arrived, and nobody told us.",
        "resolved",
        "We are sorry. The order was lost in the kitchen. Your next meal is on us.",
    ),
]
# (name or nobody for the demo customer, phone, people, days ahead, hour, status, note)
RESERVATIONS = [
    (None, "+977 980 0000001", 2, 1, 19, "confirmed", "A quiet table if possible"),
    ("Sunita Joshi", "+977 980 0000002", 4, 0, 20, "confirmed", "Birthday"),
    ("Ramesh Oli", "+977 980 0000003", 6, 1, 18, "confirmed", ""),
    ("Nora Keller", "+977 980 0000004", 3, 1, 20, "requested", "One of us eats no gluten"),
    ("Bibek Magar", "+977 980 0000005", 8, 2, 19, "requested", "Office dinner"),
    ("Puja Khadka", "+977 980 0000006", 2, 3, 13, "requested", ""),
]
CHAT_RULES = [
    (["parking", "park", "bike"], "You can leave bikes in our yard. Cars fit on the main road."),
    (["wifi", "internet"], "Yes, we have free Wi-Fi. Ask our staff for the password."),
    (
        ["vegetarian", "vegan", "veg"],
        "Many of our dishes are vegetarian, such as the vegetable momo and dal bhat. "
        "Tell us if you eat no milk products, and we cook without ghee.",
    ),
]
GUEST_QUESTIONS = [
    "Hello!",
    "How much is the Thakali set?",
    "Can I talk to a person about a party for 20 people?",
]
TEAM_MESSAGES = [
    ("Manager", "Good morning! The mutton arrives late today, around noon."),
    ("Chef", "Noted. I will mark the Thakali set as sold out until then."),
    ("Waiter", "Terrace is set up. Table 8 wobbles, somebody please look at it."),
]
SITE = {
    "colors": ("#9c3d1e", "#ffd166"),
    "dishes": ["Thakali set", "Chicken choila", "Dal bhat", "Buff momo"],
    "title": "From Mustang to Thamel",
    "story": (
        "Our family kept an inn on the old salt route. We still grind our own timur, dry our own "
        "gundruk, and cook the lentils slowly on a low flame.\n\nCome hungry: the rice is free "
        "to refill."
    ),
    "picture": "thakali-set",
    "caption": "A Thakali set with mutton curry",
    "reserve": "The terrace fills up quickly on clear evenings.",
    "questions": [
        ("Do you have vegetarian food?", "Yes, about half of the menu. Just ask about ghee."),
        ("Can we bring children?", "Please do. We have high chairs and mild dishes."),
        ("Do you take large groups?", "Up to 30 people. Write to us a few days before."),
    ],
}
