// Node: "Classify History Lookup" (Code, Run Once for All Items).
// Only clearly unrelated office/facilities/personal reports are excluded.
// Ambiguous reports remain history-enabled so a real production incident is not hidden.
const e = $('Derive Severity and Urgency').first().json;
const text = `${e.error_summary || ''} ${e.specific_error || ''}`.toLowerCase();
const productionSignal = /\\b(customer|checkout|payment|charged|refund|order|product|catalog|search|website|web app|mobile app|api|service|server|database|deployment|deploy|release|login|sign in|outage|production|transaction|cart|inventory|pricing|image|listing|recommendation)\\b/i.test(text);
const clearlyUnrelated = /\\b(office|third floor|break room|kitchen|coffee machine|coffee maker|out of beans|printer|printing|air conditioning|\\bac\\b|office supplies|parking|meeting room|personal matter|personal device|bathroom|restroom|facilities|light bulb|water cooler)\\b/i.test(text);
const historyLookupRequired = !(clearlyUnrelated && !productionSignal);
return [{
  json: {
    ...$input.first().json,
    history_lookup_required: historyLookupRequired,
    history_lookup_reason: historyLookupRequired
      ? 'Production-related or ambiguous report; history lookup remains available.'
      : 'Clearly unrelated office/facilities/personal report; history lookup disabled.',
  },
}];
