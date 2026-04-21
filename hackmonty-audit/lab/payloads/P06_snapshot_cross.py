"""P06: Snapshot resume with abusive payloads.

This payload's sole purpose is to PAUSE the sandbox by calling a function
Monty doesn't know about, causing a snapshot_id and a function_snapshot
response. The real exploitation happens in submit.py which then POSTs a
crafted resume body. See submit.py --snapshot-abuse.
"""

# Call an unknown function so the server pauses and asks the client
# to resolve `probe_external`.
result = probe_external("hello")
print(repr(result))
