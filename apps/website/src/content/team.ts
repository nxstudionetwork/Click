/**
 * The people shown under "Our Team" on /about. Only real people, with the roles they hold.
 *
 * `photo`: a portrait in public/media/team/ (e.g. '/media/team/hemanth.webp'). Use a square or 4:5 portrait, at least
 * 800 px tall, face centred, plain background; WebP or JPG under 200 KB. Without a photo a clean monogram is shown.
 * `bio`, `focus`, `city`, `linkedin`, `email` are optional and appear in the person's popup when set.
 * Keep everything true and approved by the person: no invented bios, degrees or past employers.
 */
export interface Person {
  name: string; role: string; line: string;
  photo?: string; bio?: string; focus?: string[]; city?: string; linkedin?: string; email?: string;
}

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
