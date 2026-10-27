from flask import current_app, render_template

from ...web.flask import instance_routes, plugin_name


@instance_routes.route("/pgconf/configuration", methods=["GET"])
@plugin_name("pgconf")
def pgconf_configuration():
    current_app.instance.fetch_status()

    return render_template("configuration.html", plugin="pgconf")
