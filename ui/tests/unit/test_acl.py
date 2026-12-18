from temboardui.acl import expand_actions


def test_expand_action():
    action = "POST:/login"
    actions = expand_actions(action)
    assert actions == ["POST:/login", "*:/login", "POST:*", "*"]

    action = "GET:/settings/instances"
    actions = expand_actions(action)
    assert actions == [
        "GET:/settings/instances",
        "*:/settings/instances",
        "GET:/settings/*",
        "*:/settings/*",
        "GET:*",
        "*",
    ]

    action = "GET:/"
    actions = expand_actions(action)
    assert actions == ["GET:/", "*:/", "GET:*", "*"]

    action = "GET:/settings/instances/test"
    actions = expand_actions(action)
    assert actions == [
        "GET:/settings/instances/test",
        "*:/settings/instances/test",
        "GET:/settings/*",
        "*:/settings/*",
        "GET:/settings/instances/*",
        "*:/settings/instances/*",
        "GET:*",
        "*",
    ]
