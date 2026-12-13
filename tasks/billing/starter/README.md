# Billing report starter

Requires Python 3.11 or newer and uses only the standard library. From this directory, run:

    python -m unittest discover -s tests -v

The suite includes shared fixtures and asynchronous work. To reproduce a specific baseline failure from this directory, run e.g. python ../evidence/probe.py timing. Other case names are shared, ordering, calendar, money and files. Exit 1 indicates the targeted contract assertion failed.
