import { deleteLibraryRoute, getLibraryGpx, listLibrary } from '../RouteLibrary';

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
