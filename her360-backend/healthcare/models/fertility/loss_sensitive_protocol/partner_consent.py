"""
HER360 Fertility - category-level partner permissions (minimal, v0.1)

The user decides, category by category, what a partner may receive. Everything is OFF by default.
Only the user can change a permission. Revocation governs FUTURE disclosures only: information already
delivered to a partner cannot be recalled, and nothing here claims otherwise.

This is the seed of the Dual-Sync permission logic and will be generalised when Dual-Sync is built.
Permission changes are written to the extended event log (not the 14-column audit template: needs team approval).
"""
import loss_protocol as lp

MSG_REVOCATION_APPLIES_TO_FUTURE_SHARING = "MSG_REVOCATION_APPLIES_TO_FUTURE_SHARING"


def set_partner_permission(store, user_id, *, actor, category, granted, now=None):
    now = now or lp._now()
    rec = store.records.get(user_id)
    if rec is None:
        return lp._rejected("unknown_user")
    if actor != "user":
        return lp._rejected("actor_not_authorized")
    if category not in lp.PARTNER_CATEGORIES:
        return lp._rejected("unknown_category")
    if type(granted) is not bool:
        return lp._rejected("invalid_value")
    if rec.partner_sharing[category] is granted:
        return lp._duplicate(rec)
    rec.partner_sharing[category] = granted
    event_id = lp._new_event_id(store)
    store.events.append({"event_type": "partner_permission_changed", "event_id": event_id, "user_id": user_id,
                         "category": category, "granted": granted, "timestamp": now.isoformat(timespec="seconds")})
    store.seen_event_ids.add(event_id)
    out = {"status": "applied", "state_changed": False, "category": category, "granted": granted}
    if not granted:
        out["message_ids"] = [MSG_REVOCATION_APPLIES_TO_FUTURE_SHARING]
    return out


def partner_may_receive(store, user_id, category):
    """True only if the user explicitly granted exactly this category."""
    rec = store.records.get(user_id)
    return bool(rec and category in lp.PARTNER_CATEGORIES and rec.partner_sharing.get(category) is True)
