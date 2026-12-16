// The icons a desk may carry, by their lucide name. The page is one file, so it bundles these and not all of
// lucide; another name shows the Desks icon here and its own in aoe.
import {
  BookOpen, Bug, CalendarDays, Database, FileText, FlaskConical, GitPullRequest, Globe, Hammer, Inbox, LayoutGrid, Megaphone,
  MessageSquare, Package, Palette, Rocket, Search, Shield, Tag, Users, Wrench, type LucideIcon,
} from "lucide-react";

export const ICONS: Record<string, LucideIcon> = {
  rocket: Rocket, package: Package, tag: Tag, "book-open": BookOpen, "file-text": FileText, search: Search,
  "flask-conical": FlaskConical, bug: Bug, shield: Shield, wrench: Wrench, database: Database, globe: Globe, palette: Palette,
  megaphone: Megaphone, "message-square": MessageSquare, users: Users, "calendar-days": CalendarDays, inbox: Inbox,
  hammer: Hammer, "git-pull-request": GitPullRequest, "layout-grid": LayoutGrid,
};

export const iconOf = (name?: string): LucideIcon => (name && Object.hasOwn(ICONS, name) ? ICONS[name] : LayoutGrid);
