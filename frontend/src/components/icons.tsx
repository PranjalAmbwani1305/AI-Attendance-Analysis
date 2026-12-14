import { ReactNode } from "react";

type P = { size?: number };
const base = (size: number, children: ReactNode) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
       strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">{children}</svg>
);

export const IconOverview = ({ size = 18 }: P) => base(size, <><rect x="3.5" y="3.5" width="7" height="8" rx="1.5" /><rect x="13.5" y="3.5" width="7" height="5" rx="1.5" /><rect x="13.5" y="11.5" width="7" height="9" rx="1.5" /><rect x="3.5" y="14.5" width="7" height="6" rx="1.5" /></>);
export const IconPeople = ({ size = 18 }: P) => base(size, <><circle cx="9" cy="8" r="3.2" /><path d="M3 19.5c.4-3.2 2.7-5 6-5s5.6 1.8 6 5" /><path d="M16 5.2a3.2 3.2 0 0 1 0 6" /><path d="M18 14.8c1.6.6 2.7 2 3 4.2" /></>);
export const IconForecast = ({ size = 18 }: P) => base(size, <><path d="M3.5 17.5 9 11.5l3.5 3L20.5 6" /><path d="M15 6h5.5v5.5" /></>);
export const IconAssistant = ({ size = 18 }: P) => base(size, <><path d="M5 5.5h14a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5H11l-4.5 3.5V16.5H5A1.5 1.5 0 0 1 3.5 15V7A1.5 1.5 0 0 1 5 5.5Z" /></>);
export const IconDownload = ({ size = 16 }: P) => base(size, <><path d="M12 4v11" /><path d="m7.5 11 4.5 4.5 4.5-4.5" /><path d="M4.5 19.5h15" /></>);
export const IconSignOut = ({ size = 16 }: P) => base(size, <><path d="M9.5 4.5H6A1.5 1.5 0 0 0 4.5 6v12A1.5 1.5 0 0 0 6 19.5h3.5" /><path d="M15 8l4 4-4 4" /><path d="M19 12H9.5" /></>);
export const IconAlert = ({ size = 16 }: P) => base(size, <><path d="M12 4 3 19.5h18L12 4Z" /><path d="M12 10v4.5" /><path d="M12 17.2v.1" /></>);
export const IconSend = ({ size = 16 }: P) => base(size, <><path d="M20.5 3.5 10 14" /><path d="M20.5 3.5 14 20.5l-4-6.5-6.5-4 17-6.5Z" /></>);
export const IconCheck = ({ size = 16 }: P) => base(size, <path d="m5 12.5 4.5 4.5L19 7.5" />);
export const IconInbox = ({ size = 28 }: P) => base(size, <><path d="M3.5 13.5 6 5.5h12l2.5 8" /><path d="M3.5 13.5v5a1.5 1.5 0 0 0 1.5 1.5h14a1.5 1.5 0 0 0 1.5-1.5v-5h-5l-1.5 2.5h-3L8.5 13.5h-5Z" /></>);
