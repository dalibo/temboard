import logging

from flask import abort

logger = logging.getLogger(__name__)


class MalformedTRN(ValueError):
    pass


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

    @classmethod
    def parse(cls, trn):
        if not isinstance(trn, str):
            raise MalformedTRN("TRN must be a string")
        elems = trn.split(":", 4)
        if len(elems) != 5 or elems[0] != "trn" or elems[1] != "temboard":
            raise MalformedTRN("Malformed TRN")
        return cls(elems[2], elems[3], elems[4])

    @property
    def parent(self):
        parent = TRN(self.scope, self.type, self.name)

        if self.name != "*":
            parent.name = "*"
            if "/" in self.name:
                names = str.split(self.name, "/")
                parent.name = "/".join(names[:-1])
            return parent
        if self.type != "*":
            parent.type = "*"
            return parent
        parent.scope = "*"
        return parent

    @property
    def parents(self):
        trns = []
        trn = self
        while str(trn) != "trn:temboard:*:*:*":
            if trn not in trns:
                trns.append(trn)
            trn = trn.parent
        trns.append(trn)
        trns.append("*")
        return trns


class ACLResult:
    def __init__(self, role, action, resource, decision="allowed", rules=None):
        self.role = role
        self.action = action
        self.resource = resource
        self.decision = decision
        self.rules = rules or []

    def raise_for_decision(self):
        log_prefix = "Access <%s %s on %s> "
        log_args = (self.role, self.action, self.resource or "*")

        if self.decision == "allowed":
            logger.debug(
                log_prefix + "allowed by %s",
                *log_args,
                ", ".join(repr(s) for s in self.rules),
            )
            return True
        elif self.decision == "implicitDeny":
            logger.debug(log_prefix + "implicitly denied.", *log_args)
        else:
            logger.debug(
                log_prefix + "denied by %s",
                *log_args,
                ", ".join(repr(s) for s in self.rules if s.deny),
            )
        raise abort(403)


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
