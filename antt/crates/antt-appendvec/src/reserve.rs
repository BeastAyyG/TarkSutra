// Copyright 2026 Anthropic PBC
// SPDX-License-Identifier: Apache-2.0

//! The reservation under an [`AppendVec`](crate::AppendVec): `cap` bytes of address space
//! reserved without accessible pages (Unix PROT_NONE mapping; Windows MEM_RESERVE)
//! and made readable-writable in chunks, by the writer, as the written
//! prefix approaches the writable frontier. A too-small
//! address-space limit (`ulimit -v`) shows HERE, at reservation, as an error the caller reports
//! and exits on; nothing faults later on that account.

use std::ptr::NonNull;
use std::sync::atomic::{AtomicUsize, Ordering};

/// How much of the reservation is made writable at a time: large enough that the system call
/// is rare (one per 64 MiB written), small enough that commit charge tracks use.
const CHUNK: usize = 64 << 20;

/// True only under Miri (`cargo miri` alone sets `cfg(miri)`), which checks the crate's `unsafe`
/// against Rust's aliasing and memory models (docs/parallelism.md, "Tested how"). Miri models an
/// anonymous mapping only as readable and writable, and has no `mprotect`; so under it a
/// reservation is mapped accessible at once and [`Region::ensure_writable`] only moves the
/// frontier. `false` in every other build, where its two uses fold away — and harmless were it
/// ever true of one.
#[cfg(not(windows))]
const MIRI: bool = cfg!(miri);

/// Why a reservation failed.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum ReserveError {
    /// Address reservation refused: usually the process's address-space limit (`RLIMIT_AS`, `ulimit -v`) is
    /// below what was asked; `errno` says.
    Refused { bytes: usize, errno: i32 },
    /// The OS refused to make an interner index's reservation writable (the index is
    /// committed whole when made): usually the system's commit limit under strict overcommit
    /// accounting, or a memory limit on the process; `errno` says.
    CommitRefused { bytes: usize, errno: i32 },
    /// the sizes asked for overflow the address computations
    TooLarge,
    /// the owner could not put in what it puts into every new reservation: a table was sized too
    /// small, the operating system would not commit the memory, or the owner met another limit of
    /// its own on the way. No function of this crate returns it: the owner does.
    NoRoom,
}

impl std::fmt::Display for ReserveError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match *self {
            ReserveError::Refused { bytes, errno } => {
                if bytes >= 1 << 30 {
                    write!(
                        f,
                        "cannot reserve {:.1} GiB",
                        bytes as f64 / (1u64 << 30) as f64
                    )?;
                } else {
                    write!(f, "cannot reserve {} MiB", bytes.div_ceil(1 << 20))?;
                }
                write!(
                    f,
                    " of address space: {}{}",
                    std::io::Error::from_raw_os_error(errno),
                    if cfg!(not(windows)) && errno == libc::ENOMEM {
                        " — an address-space limit such as ulimit -v is the usual cause"
                    } else {
                        ""
                    }
                )
            }
            ReserveError::CommitRefused { bytes, errno } => write!(
                f,
                "cannot commit {} MiB for an interner index: {} — the system's commit limit under \
                 strict overcommit accounting, or a memory limit on the process, is the usual cause",
                bytes.div_ceil(1 << 20),
                std::io::Error::from_raw_os_error(errno)
            ),
            ReserveError::TooLarge => write!(
                f,
                "a table size does not fit: more than 2147483647 entries (term ids and offsets \
                 are 32-bit), or a byte size that overflows"
            ),
            ReserveError::NoRoom => write!(
                f,
                "there is no room for the kernel's built-in definitions: a table is sized too small, \
                 the operating system would not commit its memory, or the thread's stack budget is \
                 all but spent"
            ),
        }
    }
}

impl std::error::Error for ReserveError {}

/// The process's address-space limit (`RLIMIT_AS`, what `ulimit -v` sets), in bytes, if it
/// has a finite one: what every reservation here counts against. For a caller sizing its
/// reservations to fit (antt's default arena under a limit).
#[cfg(not(windows))]
pub fn address_space_limit() -> Option<usize> {
    let mut rl = libc::rlimit {
        rlim_cur: 0,
        rlim_max: 0,
    };
    // SAFETY: getrlimit only writes the rlimit struct passed to it; RLIMIT_AS exists on every
    // unix this builds for.
    let rc = unsafe { libc::getrlimit(libc::RLIMIT_AS, &mut rl) };
    if rc != 0 || rl.rlim_cur == libc::RLIM_INFINITY {
        return None;
    }
    usize::try_from(rl.rlim_cur).ok()
}

/// Windows has no RLIMIT_AS equivalent; job limits constrain committed memory, not reservations.
#[cfg(windows)]
pub fn address_space_limit() -> Option<usize> {
    None
}

/// One anonymous private mapping: `len` bytes (whole pages) from `start`, of which the first
/// `writable` (a multiple of `CHUNK`, or `len`) are `PROT_READ | PROT_WRITE` and the rest
/// `PROT_NONE` (under Miri all of it is accessible: see the Miri-specific path). Unmapped on drop.
pub(crate) struct Region {
    start: NonNull<u8>,
    len: usize,
    /// bytes from `start` that are readable and writable; only grows; advanced by the one
    /// writer (ensure_writable takes &self because the Region sits in the shared AppendVec, but
    /// only the Writer calls it — a relaxed atomic is enough for its own later reads, and
    /// readers never consult it: they stay below the published length, which is below it)
    writable: AtomicUsize,
}

impl Region {
    /// Reserve `bytes` (rounded up to whole pages) aligned to at least `align`.
    pub(crate) fn reserve(bytes: usize, align: usize) -> Result<Region, ReserveError> {
        let page = page_size();
        assert!(
            align <= page,
            "alignment {align} above the page size {page}: the OS cannot guarantee it"
        );
        // ensure_writable advances the frontier by whole CHUNKs and mprotect wants page-aligned
        // addresses (it returns EINVAL otherwise — every later push would be refused, no UB)
        assert_eq!(CHUNK % page, 0, "CHUNK is not a whole number of pages");
        // at least one page, a whole number of pages
        let len = bytes
            .max(1)
            .checked_add(page - 1)
            .ok_or(ReserveError::TooLarge)?
            / page
            * page;
        // offsets into one allocation must fit an isize (`ptr::add`, `slice::from_raw_parts`); a
        // 64-bit mmap refuses such a size anyway, a 32-bit one might not
        if len > isize::MAX as usize {
            return Err(ReserveError::TooLarge);
        }
        #[cfg(windows)]
        let start = win32::reserve(len)?;
        #[cfg(not(windows))]
        let start = {
            let access = if MIRI {
                libc::PROT_READ | libc::PROT_WRITE
            } else {
                libc::PROT_NONE
            };
            // SAFETY: an anonymous private mapping at an address of the kernel's choosing, with no
            // access rights, so touching it before ensure_writable faults (which is the point) —
            // except under Miri, where it is accessible at once (see MIRI). It aliases nothing. The
            // arguments are valid for mmap(2).
            let p = unsafe {
                libc::mmap(
                    std::ptr::null_mut(),
                    len,
                    access,
                    libc::MAP_PRIVATE | libc::MAP_ANONYMOUS,
                    -1,
                    0,
                )
            };
            if p == libc::MAP_FAILED {
                return Err(ReserveError::Refused {
                    bytes: len,
                    errno: errno(),
                });
            }
            NonNull::new(p.cast::<u8>()).expect("mmap returned null without MAP_FAILED")
        };
        Ok(Region {
            start,
            len,
            writable: AtomicUsize::new(0),
        })
    }

    pub(crate) fn start(&self) -> NonNull<u8> {
        self.start
    }

    /// Make at least the first `upto` bytes writable (no-op if they already are). Called by the
    /// one writer before it writes below `upto`. `Err(errno)` if the system will not commit
    /// more (strict overcommit accounting, or a resident-memory limit).
    #[inline]
    pub(crate) fn ensure_writable(&self, upto: usize) -> Result<(), i32> {
        let have = self.writable.load(Ordering::Relaxed);
        if upto <= have {
            return Ok(());
        }
        // (checked only past the early return, which most calls take; that return needs no check, since
        // `have` never exceeds `len`)
        assert!(
            upto <= self.len,
            "asked to make bytes writable past the reservation's end"
        );
        // advance by whole chunks, never past the reservation
        let want = upto.div_ceil(CHUNK).saturating_mul(CHUNK).min(self.len);
        #[cfg(windows)]
        // SAFETY: have and want are page-aligned, have < want <= self.len, and the
        // reservation is live and owned by self. Only its sole writer calls this method.
        unsafe {
            win32::commit(self.start, have, want)?
        };
        #[cfg(not(windows))]
        if !MIRI {
            // SAFETY: [start + have, start + want) lies inside this mapping (want <= len), is
            // page-aligned at both ends (have and want are multiples of CHUNK or equal len, all
            // multiples of the page size), and making our own anonymous pages accessible affects
            // no other memory.
            let r = unsafe {
                libc::mprotect(
                    self.start.as_ptr().add(have).cast(),
                    want - have,
                    libc::PROT_READ | libc::PROT_WRITE,
                )
            };
            if r != 0 {
                return Err(errno());
            }
        }
        self.writable.store(want, Ordering::Relaxed);
        Ok(())
    }
}

impl Drop for Region {
    fn drop(&mut self) {
        // SAFETY: start/len are exactly the mapping reserve made; it is unmapped once, here,
        // when the last owner (the AppendVec, dropped after every Reader and the Writer, which
        // hold Arcs to it) goes.
        #[cfg(windows)]
        unsafe {
            win32::release(self.start);
        }
        #[cfg(not(windows))]
        {
            // SAFETY: start and len are exactly the owned reservation.
            let r = unsafe { libc::munmap(self.start.as_ptr().cast(), self.len) };
            debug_assert_eq!(r, 0, "munmap failed: errno {}", errno());
        }
    }
}

#[cfg(not(windows))]
fn page_size() -> usize {
    // SAFETY: sysconf has no preconditions.
    let p = unsafe { libc::sysconf(libc::_SC_PAGESIZE) };
    usize::try_from(p).ok().filter(|&p| p > 0).unwrap_or(4096)
}

#[cfg(windows)]
use win32::page_size;

fn errno() -> i32 {
    std::io::Error::last_os_error().raw_os_error().unwrap_or(0)
}

#[cfg(windows)]
mod win32 {
    use super::{ReserveError, errno};
    #[cfg(all(test, target_pointer_width = "64"))]
    use std::cell::Cell;
    use std::ffi::c_void;
    use std::mem::MaybeUninit;
    use std::ptr::{NonNull, null_mut};

    const MEM_COMMIT: u32 = 0x1000;
    const MEM_RESERVE: u32 = 0x2000;
    const MEM_RELEASE: u32 = 0x8000;
    const PAGE_NOACCESS: u32 = 0x01;
    const PAGE_READWRITE: u32 = 0x04;

    // One-shot refusal and real-release observation are per test thread and
    // compiled out of every non-test build. No ambient memory exhaustion.
    #[cfg(all(test, target_pointer_width = "64"))]
    std::thread_local! {
        static FAIL_NEXT_COMMIT: Cell<Option<i32>> = const { Cell::new(None) };
        static RELEASE_TRACE: Cell<Option<(usize, usize, i32)>> = const { Cell::new(None) };
    }

    #[cfg(all(test, target_pointer_width = "64"))]
    pub(super) fn fail_next_commit(error: i32) {
        FAIL_NEXT_COMMIT.set(Some(error));
    }

    #[cfg(all(test, target_pointer_width = "64"))]
    pub(super) fn start_release_trace() {
        RELEASE_TRACE.set(Some((0, 0, 0)));
    }

    #[cfg(all(test, target_pointer_width = "64"))]
    pub(super) fn release_trace() -> (usize, usize, i32) {
        RELEASE_TRACE.get().expect("release trace not started")
    }

    #[cfg(all(test, target_pointer_width = "64"))]
    pub(super) fn finish_release_trace() -> (usize, usize, i32) {
        RELEASE_TRACE.take().expect("release trace not started")
    }

    // SYSTEM_INFO from sysinfoapi.h. The initial union occupies one DWORD;
    // no member of that union is read.
    #[repr(C)]
    struct SystemInfo {
        processor: u32,
        page_size: u32,
        min_address: *mut c_void,
        max_address: *mut c_void,
        active_processor_mask: usize,
        number_of_processors: u32,
        processor_type: u32,
        allocation_granularity: u32,
        processor_level: u16,
        processor_revision: u16,
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetSystemInfo(info: *mut SystemInfo);
        fn VirtualAlloc(address: *mut c_void, size: usize, typ: u32, protect: u32) -> *mut c_void;
        fn VirtualFree(address: *mut c_void, size: usize, typ: u32) -> i32;
    }

    pub(super) fn page_size() -> usize {
        let mut info = MaybeUninit::<SystemInfo>::uninit();
        // SAFETY: GetSystemInfo fills the exact SYSTEM_INFO layout; no input fields are read.
        unsafe { GetSystemInfo(info.as_mut_ptr()) };
        // SAFETY: GetSystemInfo initializes the page-size member.
        let page = unsafe { std::ptr::addr_of!((*info.as_ptr()).page_size).read() } as usize;
        assert!(page.is_power_of_two(), "invalid Windows page size");
        page
    }

    pub(super) fn reserve(len: usize) -> Result<NonNull<u8>, ReserveError> {
        // SAFETY: null address asks the OS to choose a fresh reservation; len is nonzero,
        // page-rounded, and bounded by isize::MAX. No physical pages are committed.
        let p = unsafe { VirtualAlloc(null_mut(), len, MEM_RESERVE, PAGE_NOACCESS) };
        NonNull::new(p.cast()).ok_or_else(|| ReserveError::Refused {
            bytes: len,
            errno: errno(),
        })
    }

    pub(super) unsafe fn commit(start: NonNull<u8>, have: usize, want: usize) -> Result<(), i32> {
        // SAFETY: the caller guarantees this page-aligned interval is inside this live
        // reservation and nonempty. VirtualAlloc commits pages in place, without moving or
        // changing the contents of adjacent committed pages.
        let address = unsafe { start.as_ptr().add(have).cast::<c_void>() };
        #[cfg(all(test, target_pointer_width = "64"))]
        if let Some(error) = FAIL_NEXT_COMMIT.take() {
            return Err(error);
        }
        // SAFETY: same interval as above. MEM_COMMIT alone cannot allocate a new reservation.
        let p = unsafe { VirtualAlloc(address, want - have, MEM_COMMIT, PAGE_READWRITE) };
        if p.is_null() {
            return Err(errno());
        }
        assert_eq!(
            p, address,
            "VirtualAlloc did not commit the requested address"
        );
        Ok(())
    }

    pub(super) unsafe fn release(start: NonNull<u8>) {
        // SAFETY: exact base of our own live reservation; MEM_RELEASE requires size zero
        // and releases all reserved and committed pages in that reservation.
        let rc = unsafe { VirtualFree(start.as_ptr().cast(), 0, MEM_RELEASE) };
        debug_assert_ne!(rc, 0, "VirtualFree failed: OS error {}", errno());
        #[cfg(all(test, target_pointer_width = "64"))]
        if let Some((count, _, _)) = RELEASE_TRACE.get() {
            RELEASE_TRACE.set(Some((count + 1, start.as_ptr().addr(), rc)));
        }
    }
}

#[cfg(all(test, windows, target_pointer_width = "64"))]
mod windows_tests {
    use super::{CHUNK, Region, ReserveError, page_size, win32};
    use crate::{AppendVec, AtomicIndex, Full};
    use std::ffi::c_void;
    use std::mem::{MaybeUninit, size_of};
    use std::sync::atomic::Ordering;

    const MEM_COMMIT: u32 = 0x1000;
    const MEM_RESERVE: u32 = 0x2000;
    const MEM_PRIVATE: u32 = 0x20000;
    const PAGE_READWRITE: u32 = 0x04;
    const ERROR_COMMITMENT_LIMIT: i32 = 1455;

    // MEMORY_BASIC_INFORMATION from winnt.h; 64-bit layout (48 bytes).
    #[repr(C)]
    struct MemoryBasicInformation {
        base_address: *mut c_void,
        allocation_base: *mut c_void,
        allocation_protect: u32,
        partition_id: u16,
        region_size: usize,
        state: u32,
        protect: u32,
        typ: u32,
    }

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn VirtualQuery(
            address: *const c_void,
            info: *mut MemoryBasicInformation,
            len: usize,
        ) -> usize;
    }

    fn state(region: &Region, offset: usize) -> u32 {
        assert!(offset < region.len);
        assert_eq!(size_of::<MemoryBasicInformation>(), 48);
        let mut info = MaybeUninit::<MemoryBasicInformation>::uninit();
        // SAFETY: the address is inside the live reservation; info points to writable storage
        // with the ABI layout of MEMORY_BASIC_INFORMATION.
        let n = unsafe {
            VirtualQuery(
                region.start().as_ptr().add(offset).cast(),
                info.as_mut_ptr(),
                size_of::<MemoryBasicInformation>(),
            )
        };
        assert_eq!(n, size_of::<MemoryBasicInformation>());
        // SAFETY: exact-size successful VirtualQuery initializes state. The
        // allocation base is defined for reserved and committed pages; the
        // protection and type assertions apply only to committed pages.
        unsafe {
            let state = std::ptr::addr_of!((*info.as_ptr()).state).read();
            if matches!(state, MEM_RESERVE | MEM_COMMIT) {
                let base = std::ptr::addr_of!((*info.as_ptr()).allocation_base).read();
                assert_eq!(base, region.start().as_ptr().cast());
            }
            if state == MEM_COMMIT {
                let protect = std::ptr::addr_of!((*info.as_ptr()).protect).read();
                let typ = std::ptr::addr_of!((*info.as_ptr()).typ).read();
                assert_eq!(protect, PAGE_READWRITE);
                assert_eq!(typ, MEM_PRIVATE);
            }
            state
        }
    }

    #[test]
    fn reservation_commits_only_the_growing_prefix() {
        let page = page_size();
        let region = Region::reserve(CHUNK + page, 8).unwrap();
        let p = region.start().as_ptr();
        assert_eq!(p.addr() % page, 0);
        assert_eq!(state(&region, 0), MEM_RESERVE);
        assert_eq!(state(&region, CHUNK), MEM_RESERVE);
        region.ensure_writable(0).unwrap();
        assert_eq!(state(&region, 0), MEM_RESERVE);
        region.ensure_writable(1).unwrap();
        assert_eq!(region.writable.load(Ordering::Relaxed), CHUNK);
        assert_eq!(state(&region, CHUNK - 1), MEM_COMMIT);
        assert_eq!(state(&region, CHUNK), MEM_RESERVE);
        // SAFETY: the first page is committed, exclusively held by this test; fresh committed
        // Windows pages are zeroed.
        unsafe {
            assert_eq!(p.read(), 0);
            p.write(17);
        }
        region.ensure_writable(1).unwrap();
        region.ensure_writable(CHUNK + 1).unwrap();
        assert_eq!(region.writable.load(Ordering::Relaxed), CHUNK + page);
        assert_eq!(state(&region, CHUNK), MEM_COMMIT);
        // SAFETY: both addresses are in committed pages; no other access exists.
        unsafe {
            assert_eq!(p.read(), 17);
            assert_eq!(p.add(CHUNK).read(), 0);
        }
    }

    #[test]
    fn commit_refusal_preserves_frontier_prefix_and_retry() {
        let page = page_size();
        let region = Region::reserve(CHUNK + page, 8).unwrap();
        let p = region.start().as_ptr();
        region.ensure_writable(1).unwrap();
        // SAFETY: this test owns the first committed page exclusively.
        unsafe { p.write(37) };
        win32::fail_next_commit(ERROR_COMMITMENT_LIMIT);
        let refusal = region.ensure_writable(CHUNK + 1);
        assert_eq!(refusal, Err(ERROR_COMMITMENT_LIMIT));
        assert_eq!(region.writable.load(Ordering::Relaxed), CHUNK);
        assert_eq!(state(&region, 0), MEM_COMMIT);
        assert_eq!(state(&region, CHUNK), MEM_RESERVE);
        // SAFETY: the first page remains committed; do not touch the tail.
        unsafe { assert_eq!(p.read(), 37) };
        region.ensure_writable(CHUNK + 1).unwrap();
        assert_eq!(region.writable.load(Ordering::Relaxed), CHUNK + page);
        assert_eq!(state(&region, CHUNK), MEM_COMMIT);
        // SAFETY: both pages are now committed; the new page is zero-filled.
        unsafe {
            assert_eq!(p.read(), 37);
            assert_eq!(p.add(CHUNK).read(), 0);
        }
    }

    #[test]
    fn writer_refusal_does_not_consume_or_publish_slots() {
        let (vec, mut writer) = AppendVec::<u64>::with_capacity(2).unwrap();
        let mut reader = vec.reader();
        let errno = ERROR_COMMITMENT_LIMIT;
        let error = Full::Commit { errno };
        win32::fail_next_commit(ERROR_COMMITMENT_LIMIT);
        assert_eq!(writer.push(1), Err(error));
        win32::fail_next_commit(ERROR_COMMITMENT_LIMIT);
        assert_eq!(writer.extend_from_slice(&[1, 2]), Err(error));
        assert_eq!(writer.used(), 0);
        assert_eq!(writer.published(), 0);
        assert!(reader.is_empty());
        assert_eq!(writer.push(1), Ok(0));
        assert_eq!(writer.extend_from_slice(&[2]), Ok(1));
        writer.publish();
        reader.refresh();
        assert_eq!(reader.slice(0, 2), &[1, 2]);
    }

    #[test]
    fn index_commit_refusal_releases_the_reservation() {
        win32::start_release_trace();
        win32::fail_next_commit(ERROR_COMMITMENT_LIMIT);
        let result = AtomicIndex::with_capacity(16);
        let expected = ReserveError::CommitRefused {
            bytes: AtomicIndex::slots_for(16) * 8,
            errno: ERROR_COMMITMENT_LIMIT,
        };
        assert!(matches!(result, Err(error) if error == expected));
        let (count, base, rc) = win32::finish_release_trace();
        assert_eq!(count, 1);
        assert_ne!(base, 0);
        assert_ne!(rc, 0);
    }

    #[test]
    fn release_waits_for_last_owner_and_succeeds_once() {
        let (vec, mut writer) = AppendVec::<u8>::with_capacity(1).unwrap();
        let base = vec.region.start().as_ptr().addr();
        writer.push(17).unwrap();
        writer.publish();
        let reader = vec.reader();
        win32::start_release_trace();
        drop(vec);
        assert_eq!(win32::release_trace().0, 0);
        drop(writer);
        assert_eq!(win32::release_trace().0, 0);
        assert_eq!(reader.get(0), 17);
        drop(reader);
        let (count, released_base, rc) = win32::finish_release_trace();
        assert_eq!(count, 1);
        assert_eq!(released_base, base);
        assert_ne!(rc, 0);
    }

    #[test]
    fn zero_reservation_and_overflow_are_safe() {
        let region = Region::reserve(0, 1).unwrap();
        assert_eq!(region.len, page_size());
        assert_eq!(state(&region, 0), MEM_RESERVE);
        assert!(matches!(
            Region::reserve(usize::MAX, 1),
            Err(ReserveError::TooLarge)
        ));
    }

    #[test]
    #[should_panic(expected = "past the reservation's end")]
    fn refuses_commit_past_allocation() {
        let region = Region::reserve(1, 1).unwrap();
        let _ = region.ensure_writable(region.len + 1);
    }
}
