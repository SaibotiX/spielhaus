# rooms/swarm/app/measure/crawler.py — reads what bitmagnet says about
# itself: its own page of numbers at 127.0.0.1:3333/metrics, the one thing
# of bitmagnet's that listens besides its health page.
#
# Of the hundreds of lines only the ones in WANTED are kept, under short
# names: the process's memory and processor time, how many torrents the
# crawler wrote, how many questions it asked the DHT and how many
# descriptions it fetched from peers (with their failures), and how long
# the classifier's queue is. A line with labels is summed over all its
# label values, or picked by one label (the `status` of the queue's jobs).
# An answer longer than MAX_BYTES is not read; no answer at all means the
# crawler is not running (held, or starting), and {} is returned.

import http.client

MAX_BYTES = 2 * 1024 * 1024
WANTED = {
    "bitmagnet_process_resident_memory_bytes": "bm_rss",
    "bitmagnet_process_cpu_seconds_total": "bm_cpu_s",
    "bitmagnet_process_open_fds": "bm_fds",
    "go_goroutines": "bm_goroutines",
    "go_memstats_heap_inuse_bytes": "bm_heap",
    "go_memstats_sys_bytes": "bm_sys",
    "bitmagnet_dht_ktable_nodes_count": "bm_nodes",
    "bitmagnet_dht_ktable_hashes_count": "bm_hashes",
    "bitmagnet_dht_server_query_success_total": "bm_dht_ok",
    "bitmagnet_dht_server_query_error_total": "bm_dht_err",
    "bitmagnet_meta_info_requester_success_total": "bm_meta_ok",
    "bitmagnet_meta_info_requester_error_total": "bm_meta_err",
}
BY_LABEL = {
    "bitmagnet_dht_crawler_persisted_total": ("entity", {"Torrent": "bm_torrents",
                                                         "TorrentsTorrentSource": "bm_sources"}),
    "bitmagnet_queue_jobs_total": ("status", {"pending": "bm_q_pending", "processed": "bm_q_processed",
                                              "failed": "bm_q_failed", "retry": "bm_q_retry"}),
}


def parse(text):
    """The wanted numbers of one metrics page."""
    found = {}
    for line in text.splitlines():
        if not line or line[0] == "#":
            continue
        head, _, value = line.rpartition(" ")
        name, _, labels = head.partition("{")
        try:
            number = float(value)
        except ValueError:
            continue
        if number != number or number in (float("inf"), float("-inf")):
            continue
        if name in WANTED:
            found[WANTED[name]] = found.get(WANTED[name], 0.0) + number
        elif name in BY_LABEL:
            label, shorts = BY_LABEL[name]
            for wanted, short in shorts.items():
                if '%s="%s"' % (label, wanted) in labels:
                    found[short] = found.get(short, 0.0) + number
    return {name: (int(number) if number == int(number) else number) for name, number in found.items()}


def scrape(host="127.0.0.1", port=3333, timeout=3.0):
    """bitmagnet's numbers now, or {} when it does not answer."""
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.request("GET", "/metrics", headers={"Accept": "text/plain"})
        answer = conn.getresponse()
        body = answer.read(MAX_BYTES + 1)
        conn.close()
    except (OSError, http.client.HTTPException):
        return {}
    if answer.status != 200 or len(body) > MAX_BYTES:
        return {}
    return parse(body.decode("utf-8", "replace"))
