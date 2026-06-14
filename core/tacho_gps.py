"""GPS-слой Tacho Copilot AI — "📍 GPS Assistant v1" + "v2 Movement Analysis".

v1: инфраструктура — приём и хранение координат, текстовое состояние GPS.
v2: классификация сигнала движения (inactive/stationary/weak_movement/
possible_movement/confirmed_movement) — только внутри gps_snapshot,
без каких-либо действий и решений.

ЗАПРЕЩЕНО на этих этапах:
- определять/переключать статусы (вождение/работа/пауза/отдых) по GPS;
- делать юридические выводы, нарушения;
- отправлять сообщения водителю;
- использовать внешние API, карты, маршруты, геокодирование.

Чистые функции, без сайд-эффектов кроме явной мутации gps_state.
"""

import time
from math import atan2, cos, radians, sin, sqrt

# Сколько последних GPS-точек хранить для анализа движения.
GPS_MAX_POINTS = 10

# Точки старше этого возраста (сек) удаляются из last_points при обновлении.
GPS_MAX_POINT_AGE_SEC = 3600

# Сдвиг <= этого значения считается GPS-шумом (stationary).
GPS_NOISE_DISTANCE_M = 5

# Сдвиг >= этого значения может означать движение (weak/possible/confirmed).
POSSIBLE_MOVEMENT_MIN_DISTANCE_M = 50

# Условия confirmed_movement.
CONFIRMED_MOVEMENT_MIN_POINTS = 3
CONFIRMED_MOVEMENT_MIN_DURATION_SEC = 30
CONFIRMED_MOVEMENT_MIN_DISTANCE_M = 50
CONFIRMED_MOVEMENT_MIN_SPEED_KMH = 8.0

# Выше этой скорости — GPS-глитч, а не реальное движение грузовика.
GLITCH_MAX_SPEED_KMH = 150.0

# Минимальная длительность устойчивой остановки после движения (для GPS Stop Prompt).
STOP_DURATION_SEC = 180

MOVEMENT_LABELS = {
    "inactive": "GPS не активен",
    "stationary": "Без движения",
    "weak_movement": "Слабое движение",
    "possible_movement": "Возможное движение",
    "confirmed_movement": "Подтверждённое движение",
}


def new_gps_state() -> dict:
    """Начальное состояние GPS для нового пользователя."""
    return {
        "enabled": False,
        "last_lat": None,
        "last_lon": None,
        "last_update_ts": None,
        "accuracy_m": None,
        "last_points": [],  # последние GPS_MAX_POINTS точек: {lat, lon, ts, accuracy_m}
        "prompted_movement": False,  # anti-spam: вопрос "вы начали движение?" уже задан
        "prompted_stop": False,  # anti-spam: вопрос "вы остановились?" уже задан
        "last_confirmed_movement_ts": None,  # время последнего confirmed_movement
        "stationary_since": None,  # с какого момента наблюдается stationary после движения
    }


def normalize_gps_state(gps_state: dict) -> None:
    """Дополнить состояние GPS недостающими полями значениями по умолчанию (на месте)."""
    defaults = new_gps_state()
    for key, default in defaults.items():
        if key not in gps_state:
            gps_state[key] = default


def update_gps_position(
    gps_state: dict,
    lat: float,
    lon: float,
    accuracy_m: float | None = None,
    ts: float | None = None,
) -> None:
    """Сохранить новые координаты в gps_state (на месте). Включает GPS.

    Также добавляет точку в last_points: точки старше GPS_MAX_POINT_AGE_SEC
    удаляются, затем применяется лимит GPS_MAX_POINTS последних точек.
    """
    normalize_gps_state(gps_state)
    ts_value = ts if ts is not None else time.time()

    gps_state["enabled"] = True
    gps_state["last_lat"] = lat
    gps_state["last_lon"] = lon
    gps_state["accuracy_m"] = accuracy_m
    gps_state["last_update_ts"] = ts_value

    gps_state["last_points"].append(
        {"lat": lat, "lon": lon, "ts": ts_value, "accuracy_m": accuracy_m}
    )
    gps_state["last_points"] = [
        p for p in gps_state["last_points"]
        if ts_value - p["ts"] <= GPS_MAX_POINT_AGE_SEC
    ]
    gps_state["last_points"] = gps_state["last_points"][-GPS_MAX_POINTS:]


def update_movement_tracking(gps_state: dict, movement_status: str, ts: float | None = None) -> None:
    """Обновить служебные поля отслеживания остановки после движения (на месте).

    - при confirmed_movement: запомнить время, сбросить stationary_since и prompted_stop;
    - при stationary после confirmed_movement: запустить отсчёт stationary_since
      (один раз, если ещё не запущен).
    """
    normalize_gps_state(gps_state)
    ts_value = ts if ts is not None else time.time()

    if movement_status == "confirmed_movement":
        gps_state["last_confirmed_movement_ts"] = ts_value
        gps_state["stationary_since"] = None
        gps_state["prompted_stop"] = False
    elif movement_status == "stationary":
        if (
            gps_state.get("last_confirmed_movement_ts") is not None
            and gps_state.get("stationary_since") is None
        ):
            gps_state["stationary_since"] = ts_value


def _haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Расстояние между двумя точками (метры) по формуле гаверсинуса."""
    earth_radius_m = 6_371_000.0
    p1, p2 = radians(lat1), radians(lat2)
    dphi = radians(lat2 - lat1)
    dlambda = radians(lon2 - lon1)
    a = sin(dphi / 2) ** 2 + cos(p1) * cos(p2) * sin(dlambda / 2) ** 2
    return 2 * earth_radius_m * atan2(sqrt(a), sqrt(1 - a))


def _classify_movement(last_points: list[dict]) -> tuple[str, str, float, float]:
    """Классифицировать сигнал движения по сохранённым точкам.

    Возвращает (movement_status, movement_label, distance_window_m, avg_speed_kmh).
    """
    if len(last_points) < 2:
        status = "stationary"
        return status, MOVEMENT_LABELS[status], 0.0, 0.0

    distance_m = 0.0
    for a, b in zip(last_points, last_points[1:]):
        distance_m += _haversine_m(a["lat"], a["lon"], b["lat"], b["lon"])

    duration_sec = last_points[-1]["ts"] - last_points[0]["ts"]
    avg_speed_kmh = (distance_m / duration_sec * 3.6) if duration_sec > 0 else 0.0

    if distance_m <= GPS_NOISE_DISTANCE_M:
        status = "stationary"
    elif distance_m < POSSIBLE_MOVEMENT_MIN_DISTANCE_M:
        status = "weak_movement"
    else:
        is_confirmed = (
            len(last_points) >= CONFIRMED_MOVEMENT_MIN_POINTS
            and duration_sec >= CONFIRMED_MOVEMENT_MIN_DURATION_SEC
            and distance_m >= CONFIRMED_MOVEMENT_MIN_DISTANCE_M
            and CONFIRMED_MOVEMENT_MIN_SPEED_KMH <= avg_speed_kmh <= GLITCH_MAX_SPEED_KMH
        )
        status = "confirmed_movement" if is_confirmed else "possible_movement"

    return status, MOVEMENT_LABELS[status], round(distance_m, 1), round(avg_speed_kmh, 1)


def gps_snapshot(gps_state: dict) -> dict:
    """Текущее состояние GPS для отображения и анализа.

    {enabled, last_update_ts, accuracy_m, status,
     movement_status, movement_label, distance_window_m, avg_speed_kmh}
    """
    normalize_gps_state(gps_state)
    is_active = gps_state["enabled"] and gps_state["last_update_ts"] is not None
    status = "active" if is_active else "inactive"

    if is_active:
        movement_status, movement_label, distance_window_m, avg_speed_kmh = _classify_movement(
            gps_state["last_points"]
        )
    else:
        movement_status = "inactive"
        movement_label = MOVEMENT_LABELS["inactive"]
        distance_window_m = 0.0
        avg_speed_kmh = 0.0

    return {
        "enabled": gps_state["enabled"],
        "last_update_ts": gps_state["last_update_ts"],
        "accuracy_m": gps_state["accuracy_m"],
        "status": status,
        "movement_status": movement_status,
        "movement_label": movement_label,
        "distance_window_m": distance_window_m,
        "avg_speed_kmh": avg_speed_kmh,
    }
