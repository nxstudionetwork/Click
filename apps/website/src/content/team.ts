/**
 * The people shown under "Our Team" on /about. Only real people, with the roles they hold.
 * `photo`: a file in public/media/team/ (e.g. '/media/team/hemanth.webp'); without one, a clean monogram is shown.
 * Keep `line` to what is true about the role. No invented bios, degrees or past employers.
 */
export interface Person { name: string; role: string; line: string; photo?: string; linkedin?: string }

export const TEAM: Person[] = [
  { name: 'Hemanth Chinthala', role: 'CEO & Technology', line: 'Leads Click. and the technology that runs it.' },
  { name: 'Sandeep', role: 'Organizer', line: 'Brings people, partners and plans together.' },
  { name: 'Arjun Rao', role: 'Core Team', line: 'Part of the core team building Click.' },
  { name: 'Shiva', role: 'Core Team', line: 'Part of the core team building Click.' },
];

export const PRINCIPLES: { title: string; line: string }[] = [
  { title: 'Earn trust every day', line: 'Honest prices, honest timings and honest answers, even when the answer is “not yet”.' },
  { title: 'Local first', line: 'Click. succeeds when the shops, kitchens and drivers around you succeed.' },
  { title: 'Connected, not crowded', line: 'More possibilities should make life simpler, not the app busier.' },
  { title: 'Grow carefully', line: 'One city at a time, done properly, before the next.' },
];
