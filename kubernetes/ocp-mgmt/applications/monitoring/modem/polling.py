"""Hitron polling intervals and freshness limits shared with the dashboard."""

TICK = 60
SPECTRUM = 'getSpectrumRtData.asp?callback=hitron'

# Read the system clock immediately before any spectrum request.
SOURCES = {
    'system': ('getSysInfo.asp', TICK),
    'spectrum': (SPECTRUM, 300),
    'provisioning': ('getCMInit.asp', TICK),
    'events': ('status_log.asp', TICK),
    'wan': ('getCmDocsisWan.asp', TICK),
    'ethernet': ('getLinkStatus.asp', TICK),
    'downstream': ('dsinfo.asp', 120),
    'upstream': ('usinfo.asp', 120),
    'ofdm': ('dsofdminfo.asp', 120),
    'ofdma': ('usofdminfo.asp', 120),
    'model': ('system_model.asp', 3600),
}


def max_age(source):
    # Allow for one Alloy scrape interval and scheduling/collection jitter.
    return SOURCES[source][1] + 90
