# rooms/anki/app/bridge/ops_hosted.py — the calls of Anki's own pages. The
# room shows three screens exactly as the desktop program has them (a deck's
# options, the statistics, a card's history): they are web pages that ship
# inside the official build, and each asks Anki's core for what it shows by
# posting a small binary message under a method's name.
#
# This is the fence around that: only the methods listed here are passed on,
# each to the one function of Anki's core that the desktop program passes it
# to (the desktop program's own list of such methods). The list holds what those
# three screens need and nothing that takes a path, reads a file, fetches an
# address or imports anything. The room's program keeps the same list
# (app/hosted/calls.py) and refuses first.

import base64

import kit

# method as the page posts it -> the function of Anki's core
WORK = {
    "i18nResources": "i18n_resources",
    # statistics
    "graphs": "graphs",
    "getGraphPreferences": "get_graph_preferences",
    "setGraphPreferences": "set_graph_preferences",
    # a card's history
    "cardStats": "card_stats",
    "getReviewLogs": "get_review_logs",
    # a deck's options
    "getDeckConfigsForUpdate": "get_deck_configs_for_update",
    "updateDeckConfigs": "update_deck_configs",
    "getIgnoredBeforeCount": "get_ignored_before_count",
    "getRetentionWorkload": "get_retention_workload",
    "computeFsrsParams": "compute_fsrs_params",
    "computeOptimalRetention": "compute_optimal_retention",
    "evaluateParamsLegacy": "evaluate_params_legacy",
    "getOptimalRetentionParameters": "get_optimal_retention_parameters",
    "simulateFsrsReview": "simulate_fsrs_review",
    "simulateFsrsWorkload": "simulate_fsrs_workload",
    "getConfigJson": "get_config_json",
    "setConfigJson": "set_config_json",
    "getConfigBool": "get_config_bool",
    "getDeckNames": "get_deck_names",
    "congratsInfo": "congrats_info",
}
# asked while one of the above is still computing: how far it is, and stop
QUICK = {
    "latestProgress": "latest_progress",
    "setWantsAbort": "set_wants_abort",
}


def _pass(engine, table, args):
    name = table.get(args.get("method"))
    if name is None:
        raise kit.Refused("not_listed", "That call is not one the room passes on.")
    try:
        body = base64.b64decode(kit.text(args, "body", 16 * 1024 * 1024), validate=True)
    except ValueError:
        raise kit.Refused("bad_request", "The request was not understood (body).")
    return {"body": base64.b64encode(getattr(engine.backend, name + "_raw")(body)).decode("ascii")}


@kit.op("hosted.call")
def call(engine, args):
    engine.need()
    return _pass(engine, WORK, args)


@kit.op("hosted.quick", lane="fast")
def quick(engine, args):
    return _pass(engine, QUICK, args)
