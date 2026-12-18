"""用兩點直線距離估算移動時間、交通方式和交通費（第一版不呼叫地圖 API）"""

import math


def distance_km(a, b):
    """haversine 公式算地球表面兩點的直線距離"""
    r = 6371.0
    lat1, lng1, lat2, lng2 = map(math.radians, [a["lat"], a["lng"], b["lat"], b["lng"]])
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
    return 2 * r * math.asin(math.sqrt(h))


def estimate_leg(a, b, transport):
    """估算從 a 到 b 的一段移動

    回傳 {"mode": "none" | "walk" | "transit", "minutes": int, "distance_km": float}
    """
    if a["id"] == b["id"]:
        return {"mode": "none", "minutes": 0, "distance_km": 0.0}

    dist = distance_km(a, b)
    walking = transport["walking"]
    transit = transport["transit"]

    if dist <= walking["max_distance_km"]:
        minutes = dist * walking["detour_factor"] / walking["speed_kmh"] * 60
        mode = "walk"
    else:
        minutes = transit["overhead_min"] + dist * transit["detour_factor"] / transit["speed_kmh"] * 60
        mode = "transit"

    return {"mode": mode, "minutes": math.ceil(minutes), "distance_km": round(dist, 2)}


def transit_label(transport, default="大眾運輸"):
    """「搭車」那一段怎麼稱呼：沒有大眾運輸的地方（冰島環島）transit.label 寫「開車」"""
    return transport["transit"].get("label", default)


def transport_cost(transit_rides, transport):
    """搭乘次數乘單程票價，超過一日票價就改買一日票；day_ticket 是 null 代表這個城市沒有一日票"""
    fares = transport["fares"]
    if transit_rides <= 0:
        return 0.0
    total = transit_rides * fares["single_ride"]
    if fares.get("day_ticket") is not None:
        total = min(total, fares["day_ticket"])
    return round(total, 2)
