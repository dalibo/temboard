from flask import current_app, render_template

from ...web.flask import instance_routes, plugin_name

PLUGIN_NAME = "maintenance"


@instance_routes.route("/maintenance")
@plugin_name(PLUGIN_NAME)
def maintenance():
    current_app.instance.fetch_status()
    return render_template("maintenance/index.html", plugin=PLUGIN_NAME)


@instance_routes.route("/maintenance/<database>/schema/<schema>/table/<table>")
@plugin_name(PLUGIN_NAME)
def table(database, schema, table):
    current_app.instance.fetch_status()
    return render_template(
        "maintenance/table.html",
        plugin=PLUGIN_NAME,
        database=database,
        schema=schema,
        table=table,
    )


@instance_routes.route("/maintenance/<database>/schema/<schema>")
@plugin_name(PLUGIN_NAME)
def schema(database, schema):
    current_app.instance.fetch_status()
    return render_template(
        "maintenance/schema.html", plugin=PLUGIN_NAME, database=database, schema=schema
    )


@instance_routes.route("/maintenance/<database>")
@plugin_name(PLUGIN_NAME)
def database(database):
    current_app.instance.fetch_status()
    return render_template(
        "maintenance/database.html", plugin=PLUGIN_NAME, database=database
    )
