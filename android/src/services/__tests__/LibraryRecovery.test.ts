import { listLibraryPois } from '../PoiLibrary';
import { deleteLibraryRoute, getLibraryGpx, listLibrary, readRouteDeleted, saveToLibrary } from '../RouteLibrary';

const mockFiles = new Map<string, string>();
jest.mock('react-native-fs', () => ({
  DocumentDirectoryPath: '/files',
  exists: async (path: string) => mockFiles.has(path),
  readFile: async (path: string) => mockFiles.get(path),
  mkdir: async () => {},
  unlink: async (path: string) => { mockFiles.delete(path); },
  writeFile: async (path: string, data: string) => {
    if (path.endsWith('/deleted.json')) throw new Error('disk error');
    mockFiles.set(path, data);
  },
  moveFile: async (from: string, to: string) => {
    mockFiles.set(to, mockFiles.get(from)!);
    mockFiles.delete(from);
  },
}));

beforeEach(() => mockFiles.clear());

test('a failed deletion history write keeps the Route accessible', async () => {
  mockFiles.set('/files/route_library/index.json', '[{"id":"test"}]');
  mockFiles.set('/files/route_library/test.gpx', '<gpx/>');
  await expect(deleteLibraryRoute('test')).rejects.toThrow('disk error');
  expect(await listLibrary()).toEqual([{ id: 'test' }]);
  expect(await getLibraryGpx('test')).toBe('<gpx/>');
});

test.each([
  '{"pois":[null]}', '{"pois":[{"id":"missing-fields"}]}', '{"deleted":[{}]}',
  '{"deleted":[{"id":"old","at":"bad"}]}',
])('keeps damaged POI Library rows for recovery (%s)', async raw => {
  const path = '/files/poi_library/index.json';
  mockFiles.set(path, raw);
  expect(await listLibraryPois()).toEqual([]);
  expect([...mockFiles].some(([p, data]) => p.startsWith(path + '.damaged-') && data === raw)).toBe(true);
});

test('keeps an invalid Route deletion for recovery', async () => {
  const path = '/files/route_library/deleted.json';
  mockFiles.set(path, '[{}]');
  expect(await readRouteDeleted()).toEqual([]);
  expect([...mockFiles].some(([p, data]) => p.startsWith(path + '.damaged-') && data === '[{}]')).toBe(true);
});

test.each(['[{"id":"a","name":"Tour"', '{"id":"a"}', '[null]', '[{"name":"no id"}]'])(
  'keeps a damaged Route list for recovery before a save replaces it (%s)', async raw => {
    const path = '/files/route_library/index.json';
    mockFiles.set(path, raw);
    await saveToLibrary('New', '<gpx/>', { distanceM: 1, ascentM: 0, points: [] });
    expect((await listLibrary()).map(r => r.name)).toEqual(['New']);
    expect([...mockFiles].some(([p, data]) => p.startsWith(path + '.damaged-') && data === raw)).toBe(true);
  });
