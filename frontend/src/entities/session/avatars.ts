import ezhik from '../../static/faces/1-ezhik.webp';
import nyusha from '../../static/faces/2-nyusha.webp';
import losyash from '../../static/faces/3-losyash.webp';
import kopatych from '../../static/faces/4-kopatych.webp';
import krosh from '../../static/faces/5-krosh.webp';
import friends from '../../static/faces/friends.webp';

// Each quadrant is an independent transparent portrait, not a crop of a group scene.
function portrait(name: string, column: number, row: number) {
  return { name, src: friends, style:
    'position:absolute;max-width:none;width:200%;height:200%;left:' +
    -column * 100 + '%;top:' + -row * 100 + '%;' };
}
function face(name: string, src: string) {
  return { name, src, style: '' };
}

export const avatars = {
  krosh: face('Крош', krosh),
  ezhik: face('Ёжик', ezhik),
  nyusha: face('Нюша', nyusha),
  losyash: face('Лосяш', losyash),
  kopatych: face('Копатыч', kopatych),
  barash: portrait('Бараш', 0, 0),
  sovunya: portrait('Совунья', 1, 0),
  kar: portrait('Кар-Карыч', 0, 1),
  pin: portrait('Пин', 1, 1),
};
export type Avatar = keyof typeof avatars;
export const avatarKeys = Object.keys(avatars) as Avatar[];

export function avatarKey(id: string) { return 'smeshariki.avatar.' + id; }
export function readAvatar(id?: string): Avatar | undefined {
  if (!id) return;
  try {
    const value = localStorage.getItem(avatarKey(id));
    if (value && Object.hasOwn(avatars, value)) return value as Avatar;
  } catch { /* Private browsing can disable storage. */ }
}
export function writeAvatar(id: string, avatar?: Avatar) {
  try {
    if (avatar) localStorage.setItem(avatarKey(id), avatar);
    else localStorage.removeItem(avatarKey(id));
    return true;
  } catch { return false; }
}
