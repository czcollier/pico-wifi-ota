import { Injectable, signal } from '@angular/core';
import { getApp } from 'firebase/app';
import { doc, getFirestore, onSnapshot, setDoc, Unsubscribe } from 'firebase/firestore';

export interface FirmwareMeta {
  version: number;
  sha256: string;
  filename: string;
  sizeBytes: number;
  updatedAt: number;
}

async function computeSha256Hex(text: string): Promise<string> {
  const data = new TextEncoder().encode(text);
  const hashBuf = await crypto.subtle.digest('SHA-256', data);
  return Array.from(new Uint8Array(hashBuf), (val) => val.toString(16).padStart(2, '0')).join('');
}

/**
 * Reusable Firestore-backed OTA firmware uploader for MicroPython Pico W / Pico 2 W projects.
 * Pairs with `pico/boot.py` and `pico/ota.py` (collection: `deviceFirmware/{deviceToken}`).
 */
@Injectable({ providedIn: 'root' })
export class FirmwareOtaService {
  private unsub: Unsubscribe | null = null;
  private boundToken = '';

  readonly current = signal<FirmwareMeta | null>(null);
  readonly uploading = signal(false);
  readonly statusMessage = signal('');
  readonly errorMessage = signal('');

  bind(deviceToken: string, collectionName = 'deviceFirmware'): void {
    if (this.boundToken === deviceToken) return;
    this.unbind();
    this.boundToken = deviceToken;
    if (!deviceToken) return;

    const db = getFirestore(getApp());
    const ref = doc(db, collectionName, deviceToken);
    this.unsub = onSnapshot(
      ref,
      (snap) => {
        if (!snap.exists()) {
          this.current.set(null);
          return;
        }
        const data = snap.data();
        const code = String(data['code'] ?? '');
        this.current.set({
          version: Number(data['version'] ?? 0),
          sha256: String(data['sha256'] ?? ''),
          filename: String(data['filename'] ?? 'main.py'),
          sizeBytes: new TextEncoder().encode(code).length,
          updatedAt: Number(data['updatedAt'] ?? 0),
        });
      },
      (err) => {
        this.errorMessage.set(err.message);
      }
    );
  }

  unbind(): void {
    if (this.unsub) {
      this.unsub();
      this.unsub = null;
    }
    this.boundToken = '';
    this.current.set(null);
  }

  async uploadFirmware(
    ownerUid: string,
    deviceToken: string,
    filename: string,
    code: string,
    collectionName = 'deviceFirmware'
  ): Promise<void> {
    if (!ownerUid || !deviceToken || !code.trim()) return;
    if (code.length > 262144) {
      this.errorMessage.set('Firmware file exceeds 256 KB limit.');
      return;
    }

    this.uploading.set(true);
    this.errorMessage.set('');
    this.statusMessage.set('');

    try {
      const db = getFirestore(getApp());
      const nextVersion = (this.current()?.version ?? 0) + 1;
      const sha256 = await computeSha256Hex(code);
      const now = Date.now();

      await setDoc(doc(db, collectionName, deviceToken), {
        ownerUid,
        version: nextVersion,
        sha256,
        filename: filename.slice(0, 64) || 'main.py',
        code,
        updatedAt: now,
      });

      this.statusMessage.set(
        `Uploaded v${nextVersion} (${sha256.slice(0, 8)}...) — Pico will verify & reboot within ~15s.`
      );
    } catch (err: unknown) {
      this.errorMessage.set(err instanceof Error ? err.message : 'Firmware upload failed');
    } finally {
      this.uploading.set(false);
    }
  }
}
