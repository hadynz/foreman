/* Pictures pasted into a text box. `usePasteImages` takes them off the clipboard and keeps each with the Engine
   as soon as it is pasted; `PictureStrip` shows them under the box, small, each with a cross that removes it, and
   a click on the picture opens it large in an overlay (`PictureOverlay`). `PictureGallery` is the same without
   the crosses, for pictures already sent. */
import * as React from "react";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { XIcon } from "lucide-react";
import { api, ApiError, type Picture } from "../lib/api";
import { cn } from "../lib/utils";

/** The most pictures one text takes, and the biggest one: as the Engine holds them to. */
export const MOST_PICTURES = 6;
export const LARGEST_PICTURE = 5 * 1024 * 1024;
const KINDS = ["image/png", "image/jpeg", "image/gif", "image/webp"];

/** The pictures on the clipboard of a paste, or none. Pasted text is left to the box. */
export function pastedImages(event: React.ClipboardEvent): File[] {
  const found: File[] = [];
  for (const item of Array.from(event.clipboardData?.items ?? [])) {
    const file = item.kind === "file" && item.type.startsWith("image/") ? item.getAsFile() : null;
    if (file) found.push(file);
  }
  return found;
}

/** Take pictures off a paste into `pictures`. Where there are pictures the paste is taken over, so that the box
    does not also get the file's name; a paste of words only goes to the box as always. `setPictures` takes a
    function, so one store or a plain state can serve. `error` says why a picture was refused. */
export function usePasteImages(
  pictures: Picture[], setPictures: (change: (now: Picture[]) => Picture[]) => void, disabled = false,
) {
  const [uploading, setUploading] = React.useState(0);
  const [error, setError] = React.useState<string | null>(null);
  const count = React.useRef(pictures.length);
  count.current = pictures.length;
  const onPaste = (event: React.ClipboardEvent) => {
    const files = pastedImages(event);
    if (!files.length) return;
    event.preventDefault();
    if (disabled) return;
    setError(null);
    for (const file of files) {
      if (!KINDS.includes(file.type)) {
        setError("Paste a PNG, JPEG, GIF or WebP picture.");
      } else if (file.size > LARGEST_PICTURE) {
        setError("A picture can be at most 5 MB.");
      } else if (count.current >= MOST_PICTURES) {
        setError(`At most ${MOST_PICTURES} pictures go with one text.`);
      } else {
        count.current += 1;
        setUploading((n) => n + 1);
        api.uploadPicture(file).then(
          (picture) => setPictures((now) => [...now, picture]),
          (problem) => {
            count.current -= 1;
            setError(problem instanceof ApiError ? problem.message : "The picture was not saved. Try again.");
          },
        ).finally(() => setUploading((n) => n - 1));
      }
    }
  };
  return { onPaste, uploading, error, dismiss: () => setError(null) };
}

/** One picture opened large on black. A click anywhere, the cross or Escape closes it. */
export function PictureOverlay({ picture, onClose }: { picture: Picture; onClose: () => void }) {
  return (
    <DialogPrimitive.Root open onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-50 bg-[rgb(0_0_0/0.85)]" />
        <DialogPrimitive.Content
          aria-describedby={undefined} data-slot="picture-overlay" onClick={onClose}
          className="fixed inset-0 z-50 flex items-center justify-center p-4 outline-none">
          <DialogPrimitive.Title className="sr-only">{picture.name}</DialogPrimitive.Title>
          <DialogPrimitive.Close
            aria-label="Close the picture"
            className="absolute top-[max(0.75rem,env(safe-area-inset-top))] right-3 flex size-11 items-center justify-center rounded-full bg-[rgb(255_255_255/0.15)] text-[#fff] outline-none hover:bg-[rgb(255_255_255/0.25)] focus-visible:ring-[3px] focus-visible:ring-[rgb(255_255_255/0.6)]">
            <XIcon />
          </DialogPrimitive.Close>
          <img src={picture.url} alt={picture.name} className="max-h-full max-w-full object-contain" />
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

function Thumb({ picture, onOpen, onRemove, disabled }: {
  picture: Picture; onOpen: () => void; onRemove?: () => void; disabled?: boolean;
}) {
  return (
    <li className="relative" data-testid="picture">
      <button type="button" onClick={onOpen} aria-label={`Open ${picture.name}`} title={picture.name}
              className="block size-16 overflow-hidden rounded-md border border-border bg-muted outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50">
        <img src={picture.url} alt={picture.name} className="size-full object-cover" draggable={false} />
      </button>
      {onRemove && (
        <button type="button" onClick={onRemove} disabled={disabled} aria-label={`Remove ${picture.name}`} title="Remove"
                className="absolute -top-2 -right-2 flex size-6 after:absolute after:-inset-2 after:content-[''] items-center justify-center rounded-full border border-border bg-background text-foreground shadow-sm outline-none hover:bg-muted focus-visible:ring-[3px] focus-visible:ring-ring/50 disabled:opacity-50">
          <XIcon className="size-3.5" aria-hidden />
        </button>
      )}
    </li>
  );
}

/** The pictures pasted into a box so far, with a cross on each, a line while one is on its way, and a refusal. */
export function PictureStrip({ pictures, onRemove, uploading = 0, error, onDismiss, disabled, className }: {
  pictures: Picture[]; onRemove: (picture: Picture) => void; uploading?: number; error?: string | null;
  onDismiss?: () => void; disabled?: boolean; className?: string;
}) {
  const [open, setOpen] = React.useState<Picture | null>(null);
  if (!pictures.length && !uploading && !error) return null;
  return (
    <div className={cn("space-y-1", className)} data-testid="pictures">
      {(pictures.length > 0 || uploading > 0) && (
        <ul className="m-0 flex list-none flex-wrap gap-3 p-0 pt-2" aria-label="Pasted pictures">
          {pictures.map((picture) => (
            <Thumb key={picture.id} picture={picture} disabled={disabled}
                   onOpen={() => setOpen(picture)} onRemove={() => onRemove(picture)} />
          ))}
          {uploading > 0 && (
            <li className="flex size-16 items-center justify-center rounded-md border border-dashed border-border text-xs text-muted-foreground"
                role="status">Saving…</li>
          )}
        </ul>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}{onDismiss && <> <button type="button" className="underline" onClick={onDismiss}>Dismiss</button></>}
        </p>
      )}
      {open && <PictureOverlay picture={open} onClose={() => setOpen(null)} />}
    </div>
  );
}

/** Pictures already sent, small, each opening large on a click. Nothing without pictures. */
export function PictureGallery({ pictures, className }: { pictures?: Picture[]; className?: string }) {
  const [open, setOpen] = React.useState<Picture | null>(null);
  if (!pictures?.length) return null;
  return (
    <>
      <ul className={cn("m-0 flex list-none flex-wrap gap-2 p-0", className)} aria-label="Pictures">
        {pictures.map((picture) => <Thumb key={picture.id} picture={picture} onOpen={() => setOpen(picture)} />)}
      </ul>
      {open && <PictureOverlay picture={open} onClose={() => setOpen(null)} />}
    </>
  );
}

/** The ids of pictures, to send with the text they were pasted into. */
export const ids = (pictures: Picture[]) => pictures.map((p) => p.id);

/** The strip under a box whose pictures live in a Bench reply (`useBenchReply`). */
export function ReplyPictures({ reply, paste }: {
  reply: { pictures: Picture[]; busy: boolean; setPictures: (change: (now: Picture[]) => Picture[]) => void };
  paste: ReturnType<typeof usePasteImages>;
}) {
  return (
    <PictureStrip pictures={reply.pictures} uploading={paste.uploading} error={paste.error} onDismiss={paste.dismiss}
                  disabled={reply.busy}
                  onRemove={(gone) => reply.setPictures((now) => now.filter((p) => p.id !== gone.id))} />
  );
}
