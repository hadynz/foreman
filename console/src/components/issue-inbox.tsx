import * as React from "react";
import { api, type Project } from "../lib/api";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { asOwner, type Signed } from "./shell";
import { Loaded } from "./loaded";
import { RowSelect, SettingRows } from "./setting-row";
import { Alert } from "./ui/alert";
import { Button } from "./ui/button";
import { Checkbox } from "./ui/checkbox";
import { Input } from "./ui/input";
import {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogContent, ResponsiveDialogDescription,
  ResponsiveDialogFooter, ResponsiveDialogHeader, ResponsiveDialogTitle,
} from "./ui/responsive-dialog";

type Props = { signed: Signed; done: (message?: string) => void };

export function IssueInbox({ signed, projects, done }: Props & { projects: Project[] }) {
  const repos = projects.flatMap((p) => p.repos.filter((r) => r.issues && r.can_take_issues)
    .map((r) => ({ value: String(r.id), label: p.name + " · " + r.host_ref })));
  const [chosen, choose] = React.useState(repos[0]?.value);
  const repo = repos.find((r) => r.value === chosen);
  const request = useRequest();
  return (
    <ResponsiveDialog open onOpenChange={(open) => { if (!open && !request.busy) done(); }}>
      <ResponsiveDialogContent className="sm:max-w-xl">
        <ResponsiveDialogHeader>
          <ResponsiveDialogTitle>Import issues</ResponsiveDialogTitle>
          <ResponsiveDialogDescription>
            Choose open issues to add as drafts. Foreman adds the `foreman` label and keeps existing assignments.
          </ResponsiveDialogDescription>
          <SettingRows className="mt-2">
            <RowSelect label="Repository" value={repo?.value ?? ""} options={repos} disabled={request.busy}
                       placeholder="Choose a repository" drop onChange={(id) => { choose(id); request.setError(null); }} />
          </SettingRows>
        </ResponsiveDialogHeader>
        {repo ? <Selection key={repo.value} repo={Number(repo.value)} signed={signed} done={done} request={request} />
          : <ResponsiveDialogFooter><Button variant="outline" onClick={() => done()}>Cancel</Button></ResponsiveDialogFooter>}
      </ResponsiveDialogContent>
    </ResponsiveDialog>
  );
}

function Selection({ repo, signed, done, request }: Props & { repo: number; request: ReturnType<typeof useRequest> }) {
  const read = React.useCallback(() => api.inbox(repo), [repo]);
  const inbox = useLoaded(read, signed.onSignedOut);
  const [search, setSearch] = React.useState("");
  const [chosen, choose] = React.useState<number[]>([]);
  const terms = search.toLowerCase().trim().split(/\s+/);
  const visible = (inbox.data?.issues ?? []).filter((i) => {
    const words = ["#" + i.number, i.title, "@" + i.author, ...i.labels,
      ...(i.assignees.length ? i.assignees.map((n) => "@" + n) : ["unassigned"])].join(" ").toLowerCase();
    return terms.every((term) => words.includes(term));
  });
  const max = 100;
  const all = visible.length > 0 && visible.every((i) => chosen.includes(i.number));
  function submit() {
    request.run(() => asOwner(signed, async () => {
      const { imported, skipped } = await api.importIssues(repo, chosen);
      done("Imported " + imported.length + (imported.length === 1 ? " draft." : " drafts.")
        + (skipped.length ? " Skipped " + skipped.length + " issues that changed or were already tracked." : ""));
    }));
  }

  return (
    <>
      <div className="px-4 pb-1">
        <Input type="search" aria-label="Search issues" placeholder="Search by title, number, label, author or assignee"
               value={search} onChange={(e) => setSearch(e.target.value)} />
        {visible.length > 0 && (
          <label className="flex items-center gap-2 pt-3 text-sm">
            <Checkbox checked={all} disabled={request.busy || (!all && chosen.length >= max)}
                      onCheckedChange={(value) => choose(value
                        ? [...new Set([...chosen, ...visible.map((i) => i.number)])].slice(0, max)
                        : chosen.filter((n) => !visible.some((i) => i.number === n)))} />
            {visible.length > max ? "Select up to 100" : "Select all matching"} ({visible.length})
          </label>
        )}
      </div>
      <ResponsiveDialogBody>
        <Loaded from={inbox}>
          {({ issues }) => visible.length === 0
            ? <p className="py-4 text-sm text-muted-foreground">{issues.length ? "No matching issues." : "No open issues left to import."}</p>
            : <ul className="divide-y border-y">
                {visible.map((issue) => (
                  <li key={issue.number} className="flex items-start gap-2 py-2 text-sm">
                    <label className="flex min-w-0 flex-1 cursor-pointer items-start gap-2">
                      <Checkbox className="mt-0.5" disabled={request.busy || (!chosen.includes(issue.number) && chosen.length >= max)}
                                checked={chosen.includes(issue.number)} onCheckedChange={(value) =>
                                  choose(value ? [...chosen, issue.number] : chosen.filter((n) => n !== issue.number))} />
                      <span className="min-w-0 break-words">
                        <span className="font-medium">{issue.title}</span>
                        <span className="block text-xs text-muted-foreground">
                          {[issue.author && "by @" + issue.author, issue.assignees.map((a) => "@" + a).join(", ") || "Unassigned",
                            ...issue.labels].filter(Boolean).join(" · ")}
                        </span>
                      </span>
                    </label>
                    {/^https?:\/\//.test(issue.url) && (
                      <a href={issue.url} target="_blank" rel="noreferrer" className="font-mono text-primary underline">#{issue.number}</a>
                    )}
                  </li>
                ))}
              </ul>}
        </Loaded>
      </ResponsiveDialogBody>
      {request.error && <Alert variant="destructive">{request.error}</Alert>}
      <ResponsiveDialogFooter>
        <Button variant="outline" disabled={request.busy} onClick={() => done()}>Cancel</Button>
        <Button busy={request.busy} disabled={!chosen.length} onClick={submit}>
          {request.busy ? "Importing…" : chosen.length ? "Import " + chosen.length + (chosen.length === 1 ? " as draft" : " as drafts") : "Import as drafts"}
        </Button>
      </ResponsiveDialogFooter>
    </>
  );
}
