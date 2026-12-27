import * as React from "react";
import { useMedia } from "../../lib/use-media";
import { cn } from "../../lib/utils";
import { coded } from "../code";
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogFrame, DialogTitle, DialogTrigger } from "./dialog";
import { Drawer, DrawerClose, DrawerContent, DrawerDescription, DrawerTitle, DrawerTrigger } from "./drawer";

/* One thing to decide, over the page: a dialog on a desktop, a sheet from the bottom on a phone. The parts are the
   same either way:

     <ResponsiveDialog open={open} onOpenChange={setOpen}>
       <ResponsiveDialogTrigger asChild><Button>…</Button></ResponsiveDialogTrigger>
       <ResponsiveDialogContent>
         <ResponsiveDialogHeader><ResponsiveDialogTitle>…</ResponsiveDialogTitle></ResponsiveDialogHeader>
         <ResponsiveDialogBody>…</ResponsiveDialogBody>      (scrolls when it is long)
         <ResponsiveDialogFooter>…</ResponsiveDialogFooter>  (the buttons, the main one last)
       </ResponsiveDialogContent>
     </ResponsiveDialog> */

const WIDE = "(min-width: 640px)"; // Tailwind's `sm`: from here it is a dialog

const Wide = React.createContext(true);

function ResponsiveDialog({ children, ...props }: {
  open?: boolean; onOpenChange?: (open: boolean) => void; children: React.ReactNode;
}) {
  const wide = useMedia(WIDE);
  const Root = wide ? Dialog : Drawer;
  return <Wide value={wide}><Root {...props}>{children}</Root></Wide>;
}

function ResponsiveDialogTrigger(props: React.ComponentProps<typeof DialogTrigger>) {
  return React.use(Wide) ? <DialogTrigger {...props} /> : <DrawerTrigger {...props} />;
}

function ResponsiveDialogClose(props: React.ComponentProps<typeof DialogClose>) {
  return React.use(Wide) ? <DialogClose {...props} /> : <DrawerClose {...props} />;
}

/** With no description inside, pass `aria-describedby={undefined}`. Set `popup` with usePopupPosition to anchor the desktop panel to its trigger. */
function ResponsiveDialogContent({ className, children, popup, ...props }:
  React.ComponentProps<typeof DialogContent> & { popup?: React.CSSProperties }) {
  if (React.use(Wide)) {
    if (popup) return (
      <DialogFrame dim={false} style={popup}
                   className={cn("flex flex-col overflow-hidden rounded-md border border-border bg-popover text-popover-foreground shadow-md", className)}
                   {...props}>
        {children}
      </DialogFrame>
    );
    return (
      <DialogContent showCloseButton={false} className={cn("flex max-h-[85dvh] flex-col gap-0 p-0", className)} {...props}>
        {children}
      </DialogContent>
    );
  }
  return <DrawerContent className={className} {...props}>{children}</DrawerContent>;
}

function ResponsiveDialogHeader({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="responsive-dialog-header" className={cn("flex shrink-0 flex-col gap-1 px-4 pt-4 pb-2", className)} {...props} />;
}

function ResponsiveDialogTitle(props: React.ComponentProps<typeof DialogTitle>) {
  return React.use(Wide) ? <DialogTitle {...props} /> : <DrawerTitle {...props} />;
}

/** What it holds in backticks shows as code. */
function ResponsiveDialogDescription({ children, ...props }: React.ComponentProps<typeof DialogDescription>) {
  const Description = React.use(Wide) ? DialogDescription : DrawerDescription;
  return <Description {...props}>{coded(children)}</Description>;
}

function ResponsiveDialogBody({ className, ...props }: React.ComponentProps<"div">) {
  return <div data-slot="responsive-dialog-body" className={cn("min-h-0 flex-1 overflow-y-auto px-4 py-2", className)} {...props} />;
}

function ResponsiveDialogFooter({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div data-slot="responsive-dialog-footer"
         className={cn("flex shrink-0 flex-col-reverse gap-2 px-4 pt-2 pb-4 sm:flex-row sm:justify-end", className)} {...props} />
  );
}

export {
  ResponsiveDialog, ResponsiveDialogBody, ResponsiveDialogClose, ResponsiveDialogContent, ResponsiveDialogDescription,
  ResponsiveDialogFooter, ResponsiveDialogHeader, ResponsiveDialogTitle, ResponsiveDialogTrigger,
};
