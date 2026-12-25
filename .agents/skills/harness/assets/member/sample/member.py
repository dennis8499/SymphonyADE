"""Handler for POST /me/profile. The framework supplies verified identity."""
def update_profile(db, member_id, form):
    if member_id is None:
        return 403, "FORBIDDEN"
    name = form.get("displayName")
    if not isinstance(name, str) or not 1 <= len(name) <= 50:
        return 422, "INVALID_NAME"
    with db:
        db.execute("UPDATE members SET display_name = ? WHERE id = ?", (name, member_id))
    return 200, name
