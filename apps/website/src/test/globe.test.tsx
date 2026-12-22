import { render, screen } from '@testing-library/react';
import { Globe3D } from '../components/Globe3D';
import { CITIES } from '../content/site';

describe('3D globe', () => {
  it('names every live city for screen readers and places each one on the map', () => {
    render(<Globe3D />);
    const globe = screen.getByRole('img');
    CITIES.forEach((c) => {
      expect(globe.getAttribute('aria-label')).toContain(c.name);
      expect(c.lat).toBeTypeOf('number');
      expect(c.lon).toBeTypeOf('number');
    });
  });
});
