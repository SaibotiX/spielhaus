# rooms/world/app/pond/ponds.py — the ponds of the world as the App holds
# them: which there are (sites), and for each what the page may ask and do.
# The routes call nothing else of the package but this.

import random

from pond import keep as keepmod
from pond import planting
from pond import rules
from pond import sites as sitesmod
from pond import summaries as summariesmod
from pond.refusals import Refused

NO_KOI = "The pond knows no such koi."


class Ponds:
    def __init__(self, store, atlas, runner, ai_allowed, chance=random.random):
        # chance(): a number in [0, 1); a caller may hand in one that rolls no dice
        self._store, self._atlas, self._chance = store, atlas, chance
        self.sites = sitesmod.read(atlas)
        self.keep = keepmod.Keep(store)
        self.summaries = summariesmod.Summaries(self.keep, runner, ai_allowed)
        for site in self.sites.values():
            planting.clear(store, atlas, site)

    def site(self, address):
        """The pond with that address (grid/name), or None."""
        return self.sites.get(address)

    def state(self, site):
        return self.keep.state(site)

    def take(self, site, today, reviews, more):
        """Count the cards the page tells of; answers {"events", "state"}."""
        try:
            events = rules.take(self._store, site, today, reviews, more, self._chance)
        except rules.TooFar:
            raise Refused(400, "bad_request", "That day lies too far from the pond's last one.")
        return {"events": events, "state": self.keep.state(site)}

    def koi(self, site, number):
        """One koi with its cards, its line and whether the line is on its
        way ("asking": "", "asking" or "failed")."""
        asking = self.summaries.look(site, number)       # a line that came in is kept first
        fish = self.keep.koi(site, number)
        if fish is None:
            raise Refused(404, "no_koi", NO_KOI)
        return dict(fish, asking=asking)

    def summarize(self, site, number, cards):
        fish = self.keep.koi(site, number)
        if fish is None:
            raise Refused(404, "no_koi", NO_KOI)
        return {"asking": self.summaries.ask(site, fish, cards)}

    def trees(self, site, before):
        return self.keep.trees(site, before)

    def lost(self, site, before):
        return self.keep.lost(site, before)

    def plant(self, site, tree, dx, dy):
        planting.plant(self._store, self._atlas, site, tree, dx, dy)
        return self.keep.state(site)

    def take_back(self, site, tree):
        planting.take_back(self._store, site, tree)
        return self.keep.state(site)

    def sweep(self):
        self.summaries.sweep()
