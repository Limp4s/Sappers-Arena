"""Stable shop, daily quest and achievement definitions."""

STARTER_COINS = 100

SHOP_CATALOG = {
    # mines
    "mine_skull":      {"price": 400, "category": "mine",      "name": "Skull"},
    "mine_zap":        {"price": 500, "category": "mine",      "name": "Zap"},
    "mine_cat":        {"price": 800, "category": "mine",      "name": "Phantom Cat"},
    "mine_ghost":      {"price": 1000, "category": "mine",     "name": "Ghost"},
    "mine_flame":      {"price": 1200, "category": "mine",     "name": "Flame"},
    "mine_radiation":  {"price": 1500, "category": "mine",     "name": "Radiation"},
    "mine_biohazard":  {"price": 1500, "category": "mine",     "name": "Biohazard"},
    "mine_crown":      {"price": 5000, "category": "mine",     "name": "Crown"},
    "mine_gem":        {"price": 4000, "category": "mine",     "name": "Gem"},
    # cells
    "cell_gold":       {"price": 900, "category": "cell",      "name": "Gold Grid"},
    "cell_gold_premium": {"price": 4500, "category": "cell",   "name": "Solid Gold"},
    "cell_silver":     {"price": 2000, "category": "cell",     "name": "Silver"},
    "cell_ice_premium": {"price": 4000, "category": "cell",    "name": "Premium Ice"},
    "cell_fire_premium": {"price": 4000, "category": "cell",   "name": "Premium Flame"},
    "cell_coral":      {"price": 900, "category": "cell",      "name": "Coral Grid"},
    "cell_ice":        {"price": 900, "category": "cell",      "name": "Ice Grid"},
    "cell_retro":      {"price": 1400, "category": "cell",     "name": "Retro Green"},
    "cell_plasma":     {"price": 2400, "category": "cell",     "name": "Plasma"},
    "cell_aurora":     {"price": 3000, "category": "cell",     "name": "Aurora"},
    "cell_sunset":     {"price": 1800, "category": "cell",     "name": "Sunset"},
    "cell_violet":     {"price": 1900, "category": "cell",     "name": "Violet"},
    "cell_mono":       {"price": 1600, "category": "cell",     "name": "Monochrome"},
    "cell_rainbow_premium": {"price": 5000, "category": "cell", "name": "Rainbow"},
    # explosion FX
    "fx_gold":         {"price": 600, "category": "explosion", "name": "Gold Burst"},
    "fx_gold_premium": {"price": 4500, "category": "explosion", "name": "Liquid Gold"},
    "fx_silver":       {"price": 2000, "category": "explosion", "name": "Silver Burst"},
    "fx_ice_premium":  {"price": 4000, "category": "explosion", "name": "Premium Ice"},
    "fx_fire_premium": {"price": 4000, "category": "explosion", "name": "Premium Flame"},
    "fx_rainbow":      {"price": 1200, "category": "explosion", "name": "Rainbow"},
    "fx_rainbow_premium": {"price": 5000, "category": "explosion", "name": "Rainbow"},
    "fx_shockwave":    {"price": 1600, "category": "explosion", "name": "Shockwave"},
    "fx_void":         {"price": 1800, "category": "explosion", "name": "Void"},
    "fx_lime":         {"price": 1400, "category": "explosion", "name": "Lime Burst"},
    "fx_ultraviolet":  {"price": 2400, "category": "explosion", "name": "Ultraviolet"},
    "fx_ember":        {"price": 2600, "category": "explosion", "name": "Ember"},
    "fx_aurora":       {"price": 3000, "category": "explosion", "name": "Aurora Wave"},

    # flags
    "flag_gold":       {"price": 600, "category": "flag", "name": "Gold Flag"},
    "flag_cyan":       {"price": 900, "category": "flag", "name": "Cyan Flag"},
    "flag_coral":      {"price": 900, "category": "flag", "name": "Coral Flag"},
    "flag_ice":        {"price": 900, "category": "flag", "name": "Ice Flag"},
    "flag_lime":       {"price": 900, "category": "flag", "name": "Lime Flag"},
    "flag_violet":     {"price": 900, "category": "flag", "name": "Violet Flag"},
    "flag_silver":     {"price": 2000, "category": "flag", "name": "Silver Flag"},
    "flag_mono":       {"price": 1200, "category": "flag", "name": "Mono Flag"},
    "flag_rainbow":    {"price": 2000, "category": "flag", "name": "Rainbow Flag"},
}

DAILY_TZ_OFFSET_HOURS = 2

DAILY_QUESTS = [
    {"id": "play_1", "type": "gamesPlayed", "target": 1, "rewardCoins": 6},
    {"id": "play_3", "type": "gamesPlayed", "target": 3, "rewardCoins": 10},
    {"id": "win_1", "type": "gamesWon", "target": 1, "rewardCoins": 12},
    {"id": "win_3", "type": "gamesWon", "target": 3, "rewardCoins": 20},
    {"id": "lose_1", "type": "gamesLost", "target": 1, "rewardCoins": 8},
    {"id": "lose_3", "type": "gamesLost", "target": 3, "rewardCoins": 14},
    {"id": "flags_5", "type": "flagsPlaced", "target": 5, "rewardCoins": 6},
    {"id": "flags_20", "type": "flagsPlaced", "target": 20, "rewardCoins": 10},
    {"id": "flags_50", "type": "flagsPlaced", "target": 50, "rewardCoins": 18},
    {"id": "safe_100", "type": "safeRevealed", "target": 100, "rewardCoins": 12},
    {"id": "safe_250", "type": "safeRevealed", "target": 250, "rewardCoins": 22},
    {"id": "time_300", "type": "timePlayedSeconds", "target": 300, "rewardCoins": 10},
    {"id": "time_900", "type": "timePlayedSeconds", "target": 900, "rewardCoins": 20},
    {"id": "fast_60", "type": "winsUnder60", "target": 1, "rewardCoins": 16},
    {"id": "fast_30", "type": "winsUnder30", "target": 1, "rewardCoins": 22},
    {"id": "no_flags", "type": "winsNoFlags", "target": 1, "rewardCoins": 18},
    {"id": "flawless", "type": "winsFlawless", "target": 1, "rewardCoins": 18},
    {"id": "one_life", "type": "winsWith1Life", "target": 1, "rewardCoins": 16},
    {"id": "campaign_1", "type": "campaignWins", "target": 1, "rewardCoins": 12},
    {"id": "campaign_3", "type": "campaignWins", "target": 3, "rewardCoins": 24},
]

ACHIEVEMENTS = [
    {"id": "games_1", "title": "First Steps", "desc": "Первый шаг сделан. Дальше — больше."},
    {"id": "games_10", "title": "Getting Warm", "desc": "Разогрелся. Теперь можно и на серьёзных."},
    {"id": "games_50", "title": "Regular", "desc": "Это уже привычка, да?"},
    {"id": "games_200", "title": "Veteran", "desc": "Видел всё. И мины, и боль."},
    {"id": "games_1000", "title": "Marathon", "desc": "Ты здесь живёшь?"},
    {"id": "wins_1", "title": "First Win", "desc": "Первая победа — самая сладкая."},
    {"id": "streak_3", "title": "Win Streak 3", "desc": "Пошла серия. Не останавливайся!"},
    {"id": "streak_5", "title": "Win Streak 5", "desc": "Уверенно. Очень уверенно."},
    {"id": "streak_10", "title": "Win Streak 10", "desc": "Ты их вообще видишь насквозь?"},
    {"id": "streak_100", "title": "Win Streak 100", "desc": "Стоп. Ты точно не бот?"},
    {"id": "flawless_win", "title": "Flawless", "desc": "Чистая работа. Без царапин."},

    {"id": "speed_win_60", "title": "Quick Mind", "desc": "Думал быстро — нажимал ещё быстрее."},
    {"id": "speed_win_30", "title": "Speedrunner", "desc": "Где ты вообще нашёл время моргнуть?"},
    {"id": "speed_win_20", "title": "Lightning", "desc": "Молния. Поле даже не поняло, что произошло."},
    {"id": "speed_win_10", "title": "Speedster", "desc": "Легенда гласит: ты уже закончил до старта."},

    {"id": "flags_1", "title": "First Flag", "desc": "Первый флажок. Начинается паранойя."},
    {"id": "flags_100", "title": "Flag Master", "desc": "Ты ставишь метки как профессионал."},
    {"id": "flags_1000", "title": "Flag Legend", "desc": "Флагов больше, чем сомнений. Почти."},
    {"id": "precise_all_mines", "title": "Precise", "desc": "Win with flags on all mines."},
    {"id": "no_flags_win", "title": "No Flags", "desc": "На чистой интуиции. Или на безумии."},

    {"id": "campaign_1", "title": "Campaign Start", "desc": "Глава 1: 'А что тут сложного?'"},
    {"id": "campaign_10", "title": "Campaign 10", "desc": "Уже втянулся. Отступать поздно."},
    {"id": "campaign_half", "title": "Campaign Halfway", "desc": "Экватор пройден. Теперь будет жарче."},
    {"id": "campaign_complete", "title": "Campaign Complete", "desc": "Финал. И ты выжил. Как?"},
    {"id": "hard_lesson", "title": "Hard Lesson", "desc": "Одна ошибка и ты ошибса а ой взорвалса!"},

    {"id": "duels_1", "title": "First Duel", "desc": "Добро пожаловать в настоящую мясорубку."},
    {"id": "duel_wins_1", "title": "Duel Winner", "desc": "Первый раз всегда приятно)"},
    {"id": "ranked_10", "title": "Ranked Ready", "desc": "Рейтинг — это боль, но ты привык."},
    {"id": "duel_wins_10", "title": "Rival", "desc": "Тебя уже запомнили. И боятся."},
    {"id": "duel_wins_50", "title": "Nemesis", "desc": "Если ты в лобби — кто-то уже нервничает."},
    {"id": "comeback_1hp", "title": "Comeback", "desc": "Win with one life left."},
    {"id": "duel_streak_5", "title": "Unstoppable", "desc": "Остановить тебя некому. Пока что."},

    {"id": "rating_600", "title": "Rising", "desc": "Пошёл рост. Дальше — выше."},
    {"id": "rating_1000", "title": "Skilled", "desc": "Уже не новичок. Совсем."},
    {"id": "rating_5000", "title": "Pro", "desc": "Профи. Без вопросов."},
    {"id": "rating_10000", "title": "Elite", "desc": "Элита. Туда просто так не попадают."},
    {"id": "rating_15000", "title": "Legend", "desc": "Легенда. Живая. Опасная."},

    {"id": "coins_balance_10000", "title": "Last Money", "desc": "Ты долго копил? Или просто не тратил?"},
    {"id": "coins_earned_total_10000", "title": "Rich", "desc": "Неплохо поднялся."},

    {"id": "collect_mines_all", "title": "Collector: Mines", "desc": "Собери все скины мин."},
    {"id": "collect_cells_all", "title": "Collector: Cells", "desc": "Собери все скины клеток."},
    {"id": "collect_fx_all", "title": "Collector: FX", "desc": "Собери все эффекты взрыва."},
    {"id": "collect_flags_all", "title": "Collector: Flags", "desc": "Собери все скины флажков."},
    {"id": "collect_shop_all", "title": "Shop Completion", "desc": "Купи всё в магазине."},

    {"id": "daily_claim_1", "title": "Daily Claimer", "desc": "Забрать награду — святое."},
    {"id": "daily_streak_5", "title": "Daily Streak", "desc": "Дисциплина. Железная. Почти."},
]

# New visible challenges, followed by opaque secret placeholders (always last).
from .secret_achievements import SECRET_IDS
ACHIEVEMENTS += [
    {"id": "campaign_50", "title": "Expedition", "desc": "Complete 50 distinct campaign levels."},
    {"id": "big_board_clear", "title": "Minefield Giant", "desc": "Clear a board of at least 400 cells and 80 mines."},
    {"id": "precise_25", "title": "Precision Operator", "desc": "Clear a board with at least 25 correct flags and no incorrect flags."},
    {"id": "skin_quartet", "title": "Full Outfit", "desc": "Own at least one skin in every shop category."},
]
ACHIEVEMENTS += [{"id": aid, "secret": True} for aid in SECRET_IDS]
