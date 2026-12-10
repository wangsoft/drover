You are researching coding models for a team that hands coding tasks to them. Today is $today.

For each model below (written `agent:model`: the command-line tool that runs it, then its name), find out
on the web, from sources you can link:
- vendor: the company that made the model (anthropic, openai, google, moonshot, zhipu, deepseek, ...), not
  the tool or the proxy that serves it
- tier: strong (the best for hard coding and architecture), balanced (good everyday coding), or fast
  (quick and cheap, for simple edits)
- cost: low, medium or high, compared with the other models in this list
- use: one sentence on the coding tasks it suits, and any known weakness

$models

Rules:
- Search only for the quoted name after "search for". The rest of a model's key can name a private
  server: never put it in a search, a URL or anything you send out.
- Prefer the vendor's own pages (model cards, release notes, pricing) and independent comparisons
  (OpenRouter, Artificial Analysis, LMArena) over blogs. Every model you write needs at least one source link.
- Several names may be the same model (an alias, a dated snapshot, a "-preview"): say so in use.
- If you find nothing reliable about a model, leave it out. Do not guess from the name.
- Do not edit any file except the result file, and do not start other agents.

When you are done, write ONLY this JSON to $result, then stop:
$example
