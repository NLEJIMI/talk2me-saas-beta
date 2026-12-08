"""Original hand-authored English starter bank. IDs remain stable across edits."""
CATEGORIES=('Movies','Gaming','TV Series','Music','Countries & Cities','Sports','Famous Characters','General Knowledge')
# category | difficulty | clue | correct | distractors. Distinct subject within each category.
ROWS={
'Movies': '''Easy|🚢 🧊 💔|Titanic|Poseidon|Cast Away|The Perfect Storm
Easy|🦁 👑 🌅|The Lion King|Madagascar|The Jungle Book|Ice Age
Easy|🦈 🌊 🏖️|Jaws|Free Willy|Finding Nemo|Dolphin Tale
Easy|🦖 🧬 🏝️|Jurassic Park|King Kong|Godzilla|Rampage
Easy|👽 🚲 🌕|E.T. the Extra-Terrestrial|Arrival|Alien|Men in Black
Easy|🐠 🔎 🌊|Finding Nemo|Shark Tale|The Little Mermaid|Happy Feet
Easy|🤖 🗑️ 🌱|WALL-E|Robots|Big Hero 6|The Iron Giant
Hard|🕰️ 🚗 ⚡|Back to the Future|The Time Machine|Interstellar|Inception
Hard|🍫 🏭 🎫|Charlie and the Chocolate Factory|Matilda|Mary Poppins|Paddington
Hard|🎈 🏠 👴|Up|Inside Out|Soul|Coco
Hard|🐼 🥋 🍜|Kung Fu Panda|Mulan|Ratatouille|Bolt
Hard|🏐 🏝️ 📦|Cast Away|Life of Pi|The Beach|The Martian''',
'Gaming': '''Easy|🧱 ⛏️ 💎 🧟|Minecraft|Terraria|Fortnite|Roblox
Easy|🍄 👨‍🔧 🐢|Super Mario Bros.|Sonic the Hedgehog|Kirby|Crash Bandicoot
Easy|🟨 👻 🍒|Pac-Man|Tetris|Space Invaders|Pong
Easy|🐦 🐷 🪃|Angry Birds|Cut the Rope|Fruit Ninja|Jetpack Joyride
Easy|🔵 🦔 💍|Sonic the Hedgehog|Mega Man|Rayman|Spyro
Easy|🚗 ⚽ 🥅|Rocket League|Forza Horizon|Gran Turismo|FIFA
Easy|🟦 🟨 🟪 🧱|Tetris|Sudoku|Minesweeper|Solitaire
Hard|🔫 🌀 🧪 🍰|Portal|Half-Life|BioShock|DOOM
Hard|🐐 🏙️ 💥|Goat Simulator|Untitled Goose Game|Human Fall Flat|Fall Guys
Hard|🚀 👨‍🚀 🔴 🕵️|Among Us|Kerbal Space Program|No Man’s Sky|Astroneer
Hard|🐸 🚗 🛣️|Frogger|Temple Run|Road Rash|Crazy Taxi
Hard|🗡️ 🛡️ 🧝 🔺|The Legend of Zelda|Final Fantasy|Dragon Quest|Fire Emblem''',
'TV Series': '''Easy|☕ 🛋️ 👥|Friends|Seinfeld|The Office|Modern Family
Easy|🧪 👨‍🔬 💵|Breaking Bad|Better Call Saul|Ozark|The Wire
Easy|👑 🐉 ⚔️|Game of Thrones|The Crown|Vikings|The Tudors
Easy|🧟 🚶 🏚️|The Walking Dead|Lost|The 100|The Last Ship
Easy|🦑 🔴 🟢 💰|Squid Game|Money Heist|Alice in Borderland|Survivor
Easy|🟨 👨‍👩‍👧‍👦 🍩|The Simpsons|Family Guy|South Park|Futurama
Hard|📄 🏢 🖨️|The Office|Parks and Recreation|Community|Brooklyn Nine-Nine
Hard|🕵️ 🎻 🏠|Sherlock|Luther|House|Monk
Hard|👨‍⚕️ 🦯 💊|House|Grey’s Anatomy|ER|Scrubs
Hard|👑 🇬🇧 👸|The Crown|Downton Abbey|Bridgerton|The Royals
Hard|🛬 🏝️ 🐻‍❄️|Lost|Manifest|Survivor|The Wilds
Hard|🏴‍☠️ 🍖 🧢|One Piece|Naruto|Bleach|Dragon Ball''',
'Music': '''Easy|👑 🎸 🎤|Queen|ABBA|Oasis|Nirvana
Easy|🪲 🪲 🪲 🪲|The Beatles|The Rolling Stones|The Doors|The Who
Easy|🌶️ 🔥 🎸|Red Hot Chili Peppers|Green Day|Radiohead|Foo Fighters
Easy|🧊 🧊 👶|Ice Ice Baby|Baby Shark|Poker Face|Beat It
Easy|🃏 😐 🎤|Poker Face|Bad Romance|Halo|Umbrella
Easy|☔ 🎵 💎|Umbrella|Diamonds|Firework|Chandelier
Hard|🧱 🧱 🏫 🎸|Another Brick in the Wall|Comfortably Numb|Wish You Were Here|Time
Hard|🌍 🌬️ 🔥 🎶|Earth, Wind & Fire|Fleetwood Mac|The Police|Dire Straits
Hard|🚀 👨‍🚀 🎹|Rocket Man|Piano Man|Tiny Dancer|Your Song
Hard|🕺 🌙 👟|Moonwalk|Twist|Floss|Macarena
Hard|🎸 🪜 ☁️|Stairway to Heaven|Highway to Hell|Hotel California|Sweet Child o’ Mine
Hard|🚗 🛣️ 😈 🎸|Highway to Hell|Born to Run|Life Is a Highway|Drive''',
'Countries & Cities': '''Easy|🗼 🥐 🇫🇷|Paris|Rome|Madrid|Vienna
Easy|🗽 🍎 🏙️|New York City|Chicago|Boston|Seattle
Easy|🏛️ 🍝 🇮🇹|Rome|Athens|Lisbon|Berlin
Easy|🦘 🐨 🇦🇺|Australia|New Zealand|Canada|South Africa
Easy|🍣 🗻 🇯🇵|Japan|South Korea|Thailand|Vietnam
Easy|🔺 🐫 🇪🇬|Egypt|Morocco|Jordan|Tunisia
Hard|🌷 🚲 🇳🇱|Amsterdam|Brussels|Copenhagen|Stockholm
Hard|🎡 🌉 🇬🇧|London|Dublin|Edinburgh|Manchester
Hard|🏔️ 🧀 🇨🇭|Switzerland|Austria|Belgium|Slovenia
Hard|🧖 🦌 🇫🇮|Finland|Sweden|Norway|Iceland
Hard|🎭 🚣 🇮🇹|Venice|Florence|Milan|Naples
Hard|🧊 🌋 🇮🇸|Iceland|Greenland|Ireland|Denmark''',
'Sports': '''Easy|⚽ 🥅 👟|Football (soccer)|Rugby|Handball|Basketball
Easy|🏒 🧊 🥅|Ice hockey|Field hockey|Lacrosse|Floorball
Easy|🎾 🥎 🏆|Tennis|Badminton|Squash|Table tennis
Easy|🏀 🗑️ ⛹️|Basketball|Volleyball|Netball|Handball
Easy|🥊 🧤 🥊|Boxing|Wrestling|Judo|Fencing
Easy|🏌️ ⛳ 🕳️|Golf|Cricket|Bowling|Baseball
Hard|🥌 🧹 🧊|Curling|Ice skating|Biathlon|Bobsleigh
Hard|🏊 🚴 🏃|Triathlon|Decathlon|Pentathlon|Marathon
Hard|🎯 🏹 🥇|Archery|Darts|Shooting|Fencing
Hard|🏏 🏟️ 🧢|Cricket|Baseball|Softball|Rounders
Hard|🤺 ⚔️ 🥽|Fencing|Judo|Karate|Taekwondo
Hard|🏇 🏑 🥅|Polo|Show jumping|Dressage|Horse racing''',
'Famous Characters': '''Easy|🕷️ 🕸️ 🏙️|Spider-Man|Batman|Superman|Iron Man
Easy|🦇 🏙️ 🖤|Batman|Black Panther|Daredevil|The Flash
Easy|⚡ 👓 🪄 🦉|Harry Potter|Ron Weasley|Newt Scamander|Percy Jackson
Easy|🟢 👹 🧅|Shrek|Hulk|Grinch|Yoda
Easy|🍯 🐻 🐝|Winnie the Pooh|Paddington|Baloo|Yogi Bear
Easy|❄️ 👸 ⛄|Elsa|Ariel|Belle|Cinderella
Hard|🤠 🧸 ⭐|Woody|Buzz Lightyear|Rex|Mr. Potato Head
Hard|🔨 ⚡ 🧔|Thor|Loki|Hawkeye|Doctor Strange
Hard|🟢 👂 🧘|Yoda|Obi-Wan Kenobi|Darth Vader|Luke Skywalker
Hard|🍌 🟡 👓|Minions|SpongeBob|Pikachu|Tweety
Hard|🧽 🍍 🌊|SpongeBob SquarePants|Patrick Star|Squidward|Mr. Krabs
Hard|🌹 🏰 🦁|The Beast|Aladdin|Prince Eric|Flynn Rider''',
'General Knowledge': '''Easy|🌧️ ☀️ 🌈|Rainbow|Thunder|Snowstorm|Fog
Easy|🐝 🌼 🍯|Honey|Maple syrup|Jam|Butter
Easy|🥛 🧀 🐄|Dairy products|Grains|Seafood|Citrus fruits
Easy|🌍 🌙 🌞 🪐|Solar system|Ocean currents|Weather forecast|Food chain
Easy|🥚 🐣 🐔|Chicken life cycle|Butterfly life cycle|Frog life cycle|Salmon life cycle
Easy|🍎 🍌 🍇 🥣|Fruit salad|Vegetable soup|Pasta salad|Oatmeal
Hard|🌋 🔥 🪨|Lava|Glacier|Tornado|Sandstorm
Hard|🐛 🦋 🍃|Metamorphosis|Migration|Hibernation|Pollination
Hard|🪐 💍 🛰️|Saturn|Mars|Mercury|Earth
Hard|🧊 💧 ♨️|States of water|Photosynthesis|Magnetism|Electricity
Hard|🌿 ☀️ 💧 🍃|Photosynthesis|Respiration|Fermentation|Condensation
Hard|🧭 🧲 🧭|Magnetism|Gravity|Friction|Refraction''',
}
QUESTIONS=[]
for ci,cat in enumerate(CATEGORIES):
    for i,line in enumerate(ROWS[cat].splitlines(),1):
        difficulty,clue,answer,*wrong=line.split('|')
        QUESTIONS.append(dict(id=f'emoji-{ci+1:02d}-{i:03d}',category=cat,difficulty=difficulty,clue=clue,question={'Movies':'Guess the movie','Gaming':'Guess the game','TV Series':'Guess the series','Music':'Guess the music-related answer','Countries & Cities':'Guess the country or city','Sports':'Guess the sport','Famous Characters':'Guess the character','General Knowledge':'What do these emojis represent?'}[cat],answer=answer,distractors=wrong,language='en',active=True,version=1))
