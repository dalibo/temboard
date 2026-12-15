class TRN:
    """
    TRN represent a temboard role/resource name.
    It's a kind of path separated by `:`.

    Alice user:
    trn:temboard:core:user:alice

    pg001.bridoulou.fr instance from prod environment:
    trn:temboard:core:instance:prod/pg001.bridoulou.fr:5432
    """

    def __init__(self, scope, type, name):
        self.scope = scope
        self.type = type
        self.name = name

    def __eq__(self, value):
        if isinstance(value, TRN):
            return (self.scope, self.type, self.name) == (
                value.scope,
                value.type,
                value.name,
            )
        return NotImplemented

    def __hash__(self):
        return hash(str(self))

    def __str__(self):
        return f"trn:temboard:{self.scope}:{self.type}:{self.name}"


def expand_actions(action):
    """
    Returns the list of pattern relevant for this action.
    """
    if action == "*":
        return [action]

    actions = []
    # always include the original action
    actions.append(action)

    method, _, endpoint = action.partition(":")
    # method is specified, add wildcard for any method on the same endpoint
    if method != "*":
        actions.append("*:" + endpoint)
    endpoints_parts = endpoint.split("/")

    # add wildcard patterns for nested endpoints
    if len(endpoints_parts) > 2:
        for i in range(2, len(endpoints_parts)):
            actions.append(method + ":" + "/".join(endpoints_parts[:i]) + "/*")
            actions.append("*:" + "/".join(endpoints_parts[:i]) + "/*")

    if endpoint != "*":
        actions.append(method + ":*")
    # always include the global wildcard
    actions.append("*")
    return actions
