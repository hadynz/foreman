/* Notifications: what the factory told the owner, newest first. Opening one goes to its page and marks it read. */
import { api } from "../lib/api";
import { navigate } from "../lib/router";
import { useLoaded } from "../lib/use-loaded";
import { useRequest } from "../lib/use-request";
import { Loaded } from "../components/loaded";
import { asOwner, BarAction, canFollow, Shell, type Signed } from "../components/shell";
import { Alert } from "../components/ui/alert";
import { List, ListRow, StateWord, When } from "../components/ui/list";

export function Notifications({ signed }: { signed: Signed }) {
  const list = useLoaded(api.notifications, signed.onSignedOut, ["notifications"]);
  const all = useRequest();
  const open = useRequest();
  return (
    <Shell title="Notifications" signed={signed}
           action={(
             <BarAction variant="outline" busy={all.busy} disabled={(list.data?.unread ?? 0) === 0}
                        onClick={() => all.run(() => asOwner(signed, async () => {
                          await api.markRead(null);
                          list.reload();
                        }))}>
               Mark all read
             </BarAction>
           )}>
      {all.error && <Alert variant="destructive" className="mb-3">{all.error}</Alert>}
      {open.error && <Alert variant="destructive" className="mb-3">{open.error}</Alert>}
      <Loaded from={list}>
        {({ notifications }) => notifications.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing yet.</p>
        ) : (
          <List label="Notifications">
            {notifications.map((n) => (
              <ListRow key={n.id} tone={n.read ? "secondary" : "default"} hollow={n.read} title={n.title} strong={!n.read}
                       wrap sub={n.body && <span className="whitespace-pre-wrap">{n.body}</span>}
                       open={{
                         onClick: () => open.run(() => asOwner(signed, async () => {
                           if (!n.read) await api.markRead([n.id]);
                           if (n.link && canFollow(signed.meta.modules, n.link, n.ticket_kind)) {
                             navigate(n.link);
                           }
                           else list.reload();
                         })),
                       }}
                       age={<When at={n.at} />} ageClass="sm:w-28" endClass="sm:w-14"
                       end={!n.read ? <StateWord className="font-medium text-info">Unread</StateWord> : null}
                       className={n.read ? undefined : "bg-info/5"} />
            ))}
          </List>
        )}
      </Loaded>
    </Shell>
  );
}
