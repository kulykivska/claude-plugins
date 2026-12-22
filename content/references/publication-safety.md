# Publication-safety filter

Every post, reply, comment, repost and caption passes this filter while it is
drafted and once more on the final text. Assume any public post can be read by
an employer, a client or an official, out of context and through machine
translation.

## Block: do not publish

- Threats, calls for violence, or wishes of harm to anyone, including jokes,
  irony, memes and quotes.
- Praise or support for terrorist or extremist groups, or for violence against
  civilians.
- Hate or insults aimed at people for nationality, religion, race, sex or
  orientation.
- Statements that read as admitting to a crime, even as a joke.
- Secrets, credentials, or anyone's private data.

## Flag: offer a calmer version, the author decides

- Politics: criticism of a government, party, court or agency; protests,
  elections, calls to action. Peaceful disagreement is legitimate, so never
  call it a violation. Keep the facts and the position, drop the insults.
- Emotional wording about a war or an army.
- The author's own legal matters, documents, finances, home address, live
  location or travel plans.
- Sarcasm or slang that turns harsh when translated literally.
- Reposts and replies that endorse someone else's blocked or flagged text.
- Anything about an employer or client. If the `brand` plugin is installed, run
  its employer-safety filter as well.

## Safe

- Technology, craft, your own projects, and everyday stories without the items
  above.

## Output

Start with one line: `Safety: OK`, `Safety: FLAGGED` or `Safety: BLOCKED`. If
something was found, list each fragment, the reason and a safer version. Never
present blocked text as ready to paste.

The filter removes, softens or postpones. It never invents or changes facts to
make a post look better.
