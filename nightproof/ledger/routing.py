"""Who owns each hazard, and who gets each alert."""
from __future__ import annotations

# Tamil Nadu pilot: national highways go to NHAI (or the state NH wing), state roads to the
# Highways Department, village roads to TNRRDA / Rural Development, patrol to TN Highway Patrol.
ROAD_AUTHORITY = {
    "NH": {"primary": "NHAI project implementation unit", "also": ["TN Highway Patrol"],
           "channel": "NHAI PIU email + Rajmargyatra grievance id (1033)"},
    "SH": {"primary": "TN Highways Department (division)", "also": [], "channel": "Highways division email"},
    "MDR": {"primary": "TN Highways Department (division)", "also": [], "channel": "Highways division email"},
    "PMGSY": {"primary": "TN Rural Roads Development Agency (TNRRDA)", "also": ["Maintenance contractor via eMARG"],
              "channel": "eMARG maintenance record"},
    "URBAN": {"primary": "Municipal corporation", "also": [], "channel": "Municipal grievance portal"},
}

VEHICLE_KINDS = {"tape_fail"}
PATROL_KINDS = {"dark_vehicle", "obstruction"}


def route_owner(kind: str, route: dict | None) -> dict:
    if kind in VEHICLE_KINDS:
        return {"primary": "Regional Transport Office, TN Transport Department (enforcement wing)",
                "also": ["Vehicle owner via VAHAN registration", "Fleet operator"],
                "channel": "RTO notice; owner SMS through VAHAN (needs state data access)"}
    auth = (route or {}).get("authority") or {}
    road_class = auth.get("class", "NH" if (route or {}).get("road_type") in ("four_lane", "expressway") else "SH")
    base = dict(ROAD_AUTHORITY.get(road_class, ROAD_AUTHORITY["SH"]))
    base["also"] = list(base["also"])
    if auth.get("name"):
        base["primary"] = auth["name"]
    if kind in PATROL_KINDS:
        patrol = auth.get("patrol", "TN Highway Patrol")
        base["also"] = [patrol] + [a for a in base["also"] if a != "TN Highway Patrol"]
        base["urgent"] = True
    if road_class == "PMGSY" and auth.get("contractor"):
        base["also"].append(f"Contractor: {auth['contractor']} (maintenance period to {auth.get('maintenance_until', '?')})")
    base["road_class"] = road_class
    return base
