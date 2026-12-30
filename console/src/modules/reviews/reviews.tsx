/* Run review: an agent's look back over the factory's recent work for waste, ending in findings and suggested
   tickets. It starts nothing: the owner starts the suggested tickets they want. Here the owner turns the daily review
   on or off, says when it runs and what it runs with, runs one now, and reads every review, newest first. */
import { api, ApiError, type Review, type ReviewsAnswer } from "../../lib/api";
import { useLoaded } from "../../lib/use-loaded";
import { UpNextSummaryCard } from "../../components/up-next";
import { useRequest } from "../../lib/use-request";
import { coded } from "../../components/code";
import { Loaded } from "../../components/loaded";
import { Markdown } from "../../components/markdown";
import { PickButton } from "../../components/pick";
import { SavedSelect, SavedSwitch, SettingGroup, SettingRow } from "../../components/setting-row";
import { settingSaver } from "../../components/setup";
import { asOwner, BarAction, Shell, type Signed } from "../../components/shell";
import { OnTheClock } from "../../components/time-zone";
import { SuggestedTickets } from "./suggested";
import { ticketStateSays } from "../../components/ticket-state";
import { Alert } from "../../components/ui/alert";
import { ListBox, ListGroup, ListRow, PanelSection, PanelTitle, SectionHeader, StateWord, Tag, When } from "../../components/ui/list";

/* What the page is shown from: a review is a ticket, with its session, what it found and what it suggested, and the
   daily review is a setting. */
const TOPICS = ["tickets", "ticket", "sessions", "settings"] as const;

/** An hour of the day as a clock says it: 6 is "06:00". */
const hourSays = (hour: number) => `${String(hour).padStart(2, "0")}:00`;
const HOURS = Array.from({ length: 24 }, (_, hour) => ({ value: String(hour), label: hourSays(hour) }));

export function ReviewSettings({ signed }: { signed: Signed }) {
  const list = useLoaded(api.reviews, signed.onSignedOut, TOPICS);
  return (
    <Loaded from={list}>
      {(data) => <Daily data={data} signed={signed} onSaved={list.reload} />}
    </Loaded>
  );
}

export function Reviews({ signed }: { signed: Signed }) {
  const list = useLoaded(api.reviews, signed.onSignedOut, TOPICS);
  const run = useRequest();
  // Run one now, whether or not the daily one is on. A refusal is the Engine's own sentence.
  const runNow = () => run.run(async () => {
    try {
      await asOwner(signed, async () => {
        await api.runReview();
        list.reload();
      });
    } catch (e) {
      if (e instanceof ApiError && e.status === 409) list.reload(); // what is on the page may be behind
      throw e;
    }
  });
  return (
    <Shell title="Run review" signed={signed}
           action={<BarAction busy={run.busy} onClick={runNow}>{run.busy ? "Starting…" : "Run one now"}</BarAction>}>
      <p className="text-sm text-muted-foreground">
        An agent looks back over the factory's recent work for waste, and suggests tickets where a fix would help. It
        starts nothing: you start the suggested tickets you want.
      </p>
      {run.error && <Alert variant="destructive" className="mt-3">{run.error}</Alert>}
      <div className="mt-3">
        <Loaded from={list}>
          {(data) => (
            <>
              {data.going && <p className="mb-3 text-sm text-muted-foreground">A review is going now.</p>}
              <Daily data={data} signed={signed} onSaved={list.reload} />
              {data.up_next && (
                <>
                  <SectionHeader title="Why tickets waited in Up next" className="mt-5" />
                  <div className="max-w-160 rounded-lg border border-border bg-card p-3">
                    <UpNextSummaryCard summary={data.up_next} />
                  </div>
                </>
              )}
              <SectionHeader title="Reviews" count={data.reviews.length} className="mt-5" />
              {data.reviews.length === 0 ? (
                <p className="text-sm text-muted-foreground">No review has run yet.</p>
              ) : (
                <ol role="list" aria-label="Reviews" className="space-y-3">
                  {data.reviews.map((review) => (
                    <li key={review.id}><ReviewCard review={review} signed={signed} onChanged={list.reload} /></li>
                  ))}
                </ol>
              )}
            </>
          )}
        </Loaded>
      </div>
    </Shell>
  );
}

/** The daily review: on or off, its hour, and its pick, in the rows every setting has. Each saves as soon as it is
    chosen. They are here, not in Setup, to be beside the reviews they control. */
function Daily({ data, signed, onSaved }: { data: ReviewsAnswer; signed: Signed; onSaved: () => void }) {
  const { settings, last_skipped: skipped } = data;
  const save = settingSaver(signed, onSaved);
  // The last time the daily review was passed over is said only while no review has run since.
  const newest = data.reviews.at(0);
  const passed = skipped && (!newest || newest.created_at < skipped.at) ? skipped : null;
  return (
    <div className="max-w-160 space-y-2">
      <SettingGroup title="Daily review">
        <SavedSwitch label="Run a review every day"
                     hint={`An agent reviews the last ${data.days} days of work once a day, in a session like any other.`}
                     value={settings.review_on} onSave={(review_on) => save({ review_on })} />
        <SavedSelect label="Hour it runs" hint={<OnTheClock signed={signed} />} options={HOURS}
                     value={String(settings.review_hour)} onSave={(hour) => save({ review_hour: Number(hour) })} />
        {/* The pick is saved as soon as it is chosen; a refusal stays in the picker. */}
        <SettingRow label="Agent" hint="What a review runs with.">
          <PickButton inline label="Agent" agents={signed.meta.agents} value={settings.review_pick}
                      none="Automatic · Hard" clear="Use Automatic"
                      noneMeans="Automatic uses the Hard route for run reviews."
                      onChoose={(pick) => save({ review_pick: pick })} />
        </SettingRow>
      </SettingGroup>
      {passed && (
        <Alert variant="warning">
          The daily review was skipped on {passed.day}: {passed.why}
        </Alert>
      )}
    </div>
  );
}

/** One review, framed: a line saying when it ran and how it stands, then what it found, then the tickets it
    suggested as rows. */
function ReviewCard({ review, signed, onChanged }: { review: Review; signed: Signed; onChanged: () => void }) {
  const stopped = review.session?.state === "failed" ? review.session.end_reason : null;
  const { label, tone, hollow } = ticketStateSays(review.state);
  return (
    <ListBox>
      <ListRow as="div" tone={tone} hollow={hollow} mark={review.key} title={review.title} strong
               open={{ to: `/tickets/${review.id}` }}
               sub={review.created_by && <>started by {review.created_by === signed.owner.name ? "you" : review.created_by}</>}
               age={<When at={review.created_at} />} ageClass="sm:w-28" endClass="sm:w-44"
               end={(
                 <>
                   {review.going && <Tag variant="default">Going</Tag>}
                   <StateWord tone={tone}>{label}</StateWord>
                 </>
               )}
               below={stopped && <p className="text-sm break-words text-destructive">{coded(stopped)}</p>} />
      <PanelSection>
        <PanelTitle>Findings</PanelTitle>
        {review.findings.length === 0 ? (
          <p className="mt-1 text-sm text-muted-foreground">{review.going ? "None yet." : "It reported none."}</p>
        ) : (
          <div className="mt-1 space-y-3">
            {review.findings.map((finding, n) => (
              <Markdown key={n} className={n > 0 ? "border-t border-border pt-3" : undefined}>{finding.body}</Markdown>
            ))}
          </div>
        )}
      </PanelSection>
      <section className="divide-y divide-border">
        <ListGroup title="Suggested tickets" count={review.suggested.length} />
        {review.suggested.length === 0 ? (
          <p className="px-3 py-2 text-sm text-muted-foreground">{review.going ? "None yet." : "It suggested none."}</p>
        ) : (
          <SuggestedTickets items={review.suggested} label={`Tickets ${review.key} suggested`} signed={signed} state
                            onChanged={onChanged} />
        )}
      </section>
    </ListBox>
  );
}
