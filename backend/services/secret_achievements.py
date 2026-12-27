"""Private secret-achievement descriptions. Never include these in public definitions.

IDs are deliberately opaque. The API reveals descriptions only in the authenticated
achievement state of the account that has earned the corresponding receipt.
All calendar conditions use the server's UTC clock.
"""
SECRET_IDS = tuple(f"secret_{number:02d}" for number in range(1, 11))

# Each item is (title, condition); ordered by opaque ID.
_TRANSLATIONS = {
    "en": [
        ("New Year's Sapper", "Visit Sappers Arena on January 1 (UTC)."),
        ("Spooky Night", "Visit Sappers Arena on October 31 (UTC)."),
        ("Extra Day", "Visit Sappers Arena on February 29 (UTC)."),
        ("Unlucky Friday", "Visit Sappers Arena on Friday the 13th (UTC)."),
        ("Night Owl", "Visit Sappers Arena between 00:00 and 03:59 UTC."),
        ("One More Year", "Visit on your account anniversary, at least one year after registration (UTC)."),
        ("Lucky Seven", "Clear a board with exactly seven correct flags and no incorrect flags."),
        ("Against All Odds", "Clear a board with at least 30 mines and exactly one life left."),
        ("Silent Duelist", "Clear a duel board without ever placing a flag or losing a life."),
        ("Double Wardrobe", "Own at least two skins in each of the four shop categories."),
    ],
    "ru": [
        ("Новогодний сапёр", "Зайди в Sappers Arena 1 января по UTC."),
        ("Жуткая ночь", "Зайди в Sappers Arena 31 октября по UTC."),
        ("Лишний день", "Зайди в Sappers Arena 29 февраля по UTC."),
        ("Пятница, тринадцатое", "Зайди в игру в пятницу 13-го по UTC."),
        ("Ночная сова", "Зайди в игру с 00:00 до 03:59 по UTC."),
        ("Ещё один год", "Зайди в годовщину регистрации, не раньше чем через год (UTC)."),
        ("Счастливая семёрка", "Очисти поле ровно с семью правильными флагами и без неправильных."),
        ("Вопреки всему", "Очисти поле с 30 или более минами, оставшись с одной жизнью."),
        ("Тихий дуэлянт", "Очисти поле дуэли, ни разу не поставив флаг и не потеряв жизнь."),
        ("Двойной гардероб", "Собери минимум по два скина в каждой из четырёх категорий магазина."),
    ],
    "uk": [
        ("Новорічний сапер", "Зайди до Sappers Arena 1 січня за UTC."),
        ("Моторошна ніч", "Зайди до Sappers Arena 31 жовтня за UTC."),
        ("Зайвий день", "Зайди до Sappers Arena 29 лютого за UTC."),
        ("П'ятниця, тринадцяте", "Зайди до гри у п'ятницю 13-го за UTC."),
        ("Нічна сова", "Зайди до гри з 00:00 до 03:59 за UTC."),
        ("Ще один рік", "Зайди в річницю реєстрації, щонайменше через рік (UTC)."),
        ("Щаслива сімка", "Очисти поле рівно із сімома правильними прапорцями без помилкових."),
        ("Попри все", "Очисти поле з 30 або більше мінами, маючи одне життя."),
        ("Тихий дуелянт", "Очисти поле дуелі, не встановивши жодного прапорця й не втративши життя."),
        ("Подвійний гардероб", "Збери щонайменше по два скіни у кожній з чотирьох категорій магазину."),
    ],
    "cs": [
        ("Novoroční sapér", "Navštiv Sappers Arena 1. ledna (UTC)."),
        ("Strašidelná noc", "Navštiv Sappers Arena 31. října (UTC)."),
        ("Den navíc", "Navštiv Sappers Arena 29. února (UTC)."),
        ("Pátek třináctého", "Navštiv hru v pátek třináctého (UTC)."),
        ("Noční sova", "Navštiv hru mezi 00:00 a 03:59 UTC."),
        ("Další rok", "Navštiv hru ve výročí registrace nejdříve po roce (UTC)."),
        ("Šťastná sedmička", "Vyčisti pole s přesně sedmi správnými vlajkami a žádnou chybnou."),
        ("Navzdory všemu", "Vyčisti pole s nejméně 30 minami a jedním zbývajícím životem."),
        ("Tichý duelant", "Vyčisti duelové pole bez položení vlajky a bez ztráty života."),
        ("Dvojitý šatník", "Vlastni alespoň dva skiny v každé ze čtyř kategorií obchodu."),
    ],
    "es": [
        ("Zapador de Año Nuevo", "Visita Sappers Arena el 1 de enero (UTC)."),
        ("Noche espeluznante", "Visita Sappers Arena el 31 de octubre (UTC)."),
        ("Día extra", "Visita Sappers Arena el 29 de febrero (UTC)."),
        ("Viernes trece", "Visita el juego un viernes 13 (UTC)."),
        ("Búho nocturno", "Visita el juego entre las 00:00 y 03:59 UTC."),
        ("Un año más", "Visita el juego en el aniversario de tu registro, al menos un año después (UTC)."),
        ("Siete de la suerte", "Despeja un tablero con siete banderas correctas exactas y ninguna incorrecta."),
        ("Contra todo pronóstico", "Despeja un tablero de al menos 30 minas con una vida restante."),
        ("Duelista silencioso", "Despeja un duelo sin colocar banderas ni perder vidas."),
        ("Armario doble", "Posee al menos dos aspectos en cada una de las cuatro categorías de la tienda."),
    ],
    "fr": [
        ("Sapeur du Nouvel An", "Visite Sappers Arena le 1er janvier (UTC)."),
        ("Nuit effrayante", "Visite Sappers Arena le 31 octobre (UTC)."),
        ("Jour bonus", "Visite Sappers Arena le 29 février (UTC)."),
        ("Vendredi treize", "Visite le jeu un vendredi 13 (UTC)."),
        ("Hibou nocturne", "Visite le jeu entre 00 h 00 et 03 h 59 UTC."),
        ("Une année de plus", "Visite le jeu à la date anniversaire de ton inscription, après au moins un an (UTC)."),
        ("Sept porte-bonheur", "Nettoie un plateau avec exactement sept drapeaux corrects et aucun incorrect."),
        ("Contre toute attente", "Nettoie un plateau d'au moins 30 mines avec une seule vie restante."),
        ("Duelliste silencieux", "Nettoie un plateau de duel sans poser de drapeau ni perdre de vie."),
        ("Double garde-robe", "Possède au moins deux apparences dans chacune des quatre catégories de la boutique."),
    ],
    "de": [
        ("Neujahrspionier", "Besuche Sappers Arena am 1. Januar (UTC)."),
        ("Gruselnacht", "Besuche Sappers Arena am 31. Oktober (UTC)."),
        ("Extra-Tag", "Besuche Sappers Arena am 29. Februar (UTC)."),
        ("Freitag der 13.", "Besuche das Spiel an einem Freitag, dem 13. (UTC)."),
        ("Nachteule", "Besuche das Spiel zwischen 00:00 und 03:59 UTC."),
        ("Noch ein Jahr", "Besuche das Spiel am Jahrestag deiner Registrierung, frühestens nach einem Jahr (UTC)."),
        ("Glückliche Sieben", "Räume ein Feld mit genau sieben richtigen Flaggen und keiner falschen."),
        ("Allen Widrigkeiten zum Trotz", "Räume ein Feld mit mindestens 30 Minen und genau einem verbleibenden Leben."),
        ("Stiller Duellant", "Räume ein Duellfeld, ohne eine Flagge zu setzen oder ein Leben zu verlieren."),
        ("Doppelter Kleiderschrank", "Besitze mindestens zwei Skins in jeder der vier Shop-Kategorien."),
    ],
    "zh": [
        ("新年工兵", "在1月1日（UTC）访问 Sappers Arena。"),
        ("鬼怪之夜", "在10月31日（UTC）访问 Sappers Arena。"),
        ("额外一天", "在2月29日（UTC）访问 Sappers Arena。"),
        ("黑色星期五", "在星期五且为13日时（UTC）访问游戏。"),
        ("夜猫子", "在UTC时间00:00至03:59访问游戏。"),
        ("又一年", "在注册至少一年后的周年日（UTC）访问游戏。"),
        ("幸运七", "清空棋盘，恰好正确标记七个旗帜且无错误旗帜。"),
        ("逆风翻盘", "清空至少30颗地雷的棋盘，且只剩一条命。"),
        ("沉默决斗者", "清空决斗棋盘，不曾插旗且未损失生命。"),
        ("双重衣橱", "商店四个类别中每类至少拥有两个皮肤。"),
    ],
}


def revealed_details(unlocked):
    return {aid: {lang: {"title": values[i][0], "condition": values[i][1]}
                  for lang, values in _TRANSLATIONS.items()}
            for i, aid in enumerate(SECRET_IDS) if unlocked.get(aid)}
