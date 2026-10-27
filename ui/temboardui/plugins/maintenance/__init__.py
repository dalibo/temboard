from ...web.flask import instance_proxy


class MaintenancePlugin:
    def __init__(self, app):
        self.app = app

    def load(self):
        __import__(__name__ + ".routes")
        instance_proxy.generic_proxy("/maintenance", plugin="maintenance")
        instance_proxy.generic_proxy("/maintenance/<database>", plugin="maintenance")
        instance_proxy.generic_proxy(
            "/maintenance/<database>", method="POST", plugin="maintenance"
        )
        instance_proxy.generic_proxy(
            "/maintenance/<any(vacuum,analyze,reindex):action>/<database>",
            method="DELETE",
            plugin="maintenance",
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/<any(vacuum,analyze,reindex):action>",
            method="POST",
            plugin="maintenance",
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/<any(vacuum,analyze,reindex):action>/scheduled",
            plugin="maintenance",
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/schema/<schema>", plugin="maintenance"
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/schema/<schema>/<any(vacuum,analyze,reindex):action>/scheduled",
            plugin="maintenance",
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/schema/<schema>/table/<table>",
            plugin="maintenance",
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/schema/<schema>/<any(index,table):type>/<object>/reindex",
            method="POST",
            plugin="maintenance",
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/schema/<schema>/table/<table>/<any(vacuum,analyze):action>",
            method="POST",
            plugin="maintenance",
        )
        instance_proxy.generic_proxy(
            "/maintenance/<database>/schema/<schema>/table/<table>/<any(vacuum,analyze):action>/scheduled",
            plugin="maintenance",
        )
