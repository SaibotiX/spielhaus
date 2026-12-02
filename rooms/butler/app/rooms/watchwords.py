# rooms/butler/app/rooms/watchwords.py — the long sentences of the Watch
# room's errands that have no place left in their modules: what watch.has
# says about the series room when the episodes asked for are not there
# (rooms/watchparts.py: series_word). No errand lives here and nothing
# registers this module.

NO_MORE = ("The count asked for is too high: nothing is on its way that "
           "could bring more, so there is nothing to wait for. `%s` asks for "
           "what there is; to have more of the series, want it first "
           "(`butler help series.add`).")
NONE_WANTED = ("`butler series.add` wants seasons or episodes of it (`butler "
               "help series.add`); nothing fetches it until then, so there "
               "is nothing to wait for.")
FEWER = (" The series room looks for %d episodes in all, fewer than the %d "
         "asked for: ask here with \"episodes\": %d then.")
FEWER_OUT = (" The series room looks for %d episodes that are out, fewer than "
             "the %d asked for (the rest has not aired yet): ask here with "
             "\"episodes\": %d then.")
NOT_OUT = ("The count asked for is higher than what is out: the series room "
           "has every episode it looks for that has aired, and takes the next "
           "ones by itself when they air. Nothing can be waited for until "
           "then. `%s` asks for what there is.")
UNREAD = ("Whether the series room looks for more of it could not be read "
          "right now, so nothing is waited for here. `%s` shows it.")
