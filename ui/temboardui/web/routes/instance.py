import logging
from importlib.metadata import version

from flask import current_app as app
from flask import g, render_template

from ..flask import check_acl, instance_routes, uses_acl

logger = logging.getLogger(__name__)


@instance_routes.route("/about")
@uses_acl
def instance_about():
    check_acl()
    app.instance.fetch_status()
    return render_template(
        "instance-about.html",
        temboard_version=version("temboard"),
        instance_name=g.instance.__str__(),
        pg_data=g.instance.pg_data,
        pg_version_summary=g.instance.pg_version_summary,
        discover=g.instance.discover,
        environment=g.instance.environment.name,
    )


@app.route("/explain")
def explain():
    return render_template(
        "explain.html", nav=True, role=g.current_user, vitejs=app.vitejs
    )
