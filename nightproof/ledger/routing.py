"""Who owns each hazard, and who gets each alert."""
from __future__ import annotations

ROAD_AUTHORITY = {
    "NH": {"primary": "NHAI project implementation unit", "also": ["Highway patrol"],
           "channel": "NHAI PIU email + Rajmargyatra grievance id"},
    "SH": {"primary": "State PWD division", "also": [], "channel": "PWD division email"},
    "MDR": {"primary": "State PWD division", "also": [], "channel": "PWD division email"},
    "PMGSY": {"primary": "State rural roads agency (SRRDA)", "also": ["Maintenance contractor via eMARG"],
              "channel": "eMARG maintenance record"},
    "URBAN": {"primary": "Municipality", "also": [], "channel": "Municipal grievance portal"},
}

VEHICLE_KINDS = {"tape_fail"}
PATROL_KINDS = {"dark_vehicle", "obstruction"}


def route_owner(kind: str, route: dict | None) -> dict:
    if kind in VEHICLE_KINDS:
        return {"primary": "Regional Transport Office (enforcement wing)",
                "also": ["Vehicle owner via VAHAN registration", "Fleet operator"],
                "channel": "RTO notice; owner SMS through VAHAN (needs state data access)"}
    auth = (route or {}).get("authority") or {}
    road_class = auth.get("class", "NH" if (route or {}).get("road_type") in ("four_lane", "expressway") else "SH")
    base = dict(ROAD_AUTHORITY.get(road_class, ROAD_AUTHORITY["SH"]))
    base["also"] = list(base["also"])
    if auth.get("name"):
        base["primary"] = auth["name"]
    if kind in PATROL_KINDS:
        patrol = auth.get("patrol", "Highway patrol")
        base["also"] = [patrol] + [a for a in base["also"] if a != "Highway patrol"]
        base["urgent"] = True
    if road_class == "PMGSY" and auth.get("contractor"):
        base["also"].append(f"Contractor: {auth['contractor']} (maintenance period to {auth.get('maintenance_until', '?')})")
    base["road_class"] = road_class
    return base
