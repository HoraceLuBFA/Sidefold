#import <Foundation/Foundation.h>
#import <NetFS/NetFS.h>
#include <dispatch/dispatch.h>
#include <errno.h>
#include <fcntl.h>
#include <string.h>
#include <sys/mount.h>
#include <unistd.h>

enum {
  MountOK = 0,
  BadInput = 2,
  AuthFailed = 3,
  AlreadyExistsOrBusy = 4,
  ConnectionFailed = 5,
  MountFailed = 6
};

// Accept one UTF-8 line, with optional final LF or CRLF.
static NSString *readLine(void) {
  unsigned char buffer[8193];
  size_t used = 0;
  while (used < sizeof(buffer)) {
    ssize_t n = read(STDIN_FILENO, buffer + used, sizeof(buffer) - used);
    if (n < 0 && errno == EINTR)
      continue;
    if (n < 0)
      return nil;
    if (n == 0)
      break;
    used += (size_t)n;
  }
  if (!used || used == sizeof(buffer))
    return nil;
  if (buffer[used - 1] == '\n') {
    --used;
    if (used && buffer[used - 1] == '\r')
      --used;
  }
  NSString *raw = [[NSString alloc] initWithBytes:buffer
                                           length:used
                                         encoding:NSUTF8StringEncoding];
  if (!raw.length ||
      [raw rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet]
              .location != NSNotFound)
    return nil;
  return raw;
}

static NSString *volumeName(NSString *path) {
  if (![path hasPrefix:@"/Volumes/"])
    return nil;
  NSString *name = [path substringFromIndex:[@"/Volumes/" length]];
  if (!name.length || [name containsString:@"/"] || [name isEqual:@"."] ||
      [name isEqual:@".."])
    return nil;
  return name;
}

static NSURL *parseURL(NSString *raw) {
  if (![raw canBeConvertedToEncoding:NSASCIIStringEncoding] ||
      [raw containsString:@" "] || [raw containsString:@"\\"])
    return nil;
  NSURLComponents *c = [[NSURLComponents alloc] initWithString:raw
                                     encodingInvalidCharacters:NO];
  NSString *scheme = c.scheme.lowercaseString;
  if (![@[ @"smb", @"http", @"https" ] containsObject:scheme] ||
      !c.host.length || c.percentEncodedPassword != nil || c.query != nil ||
      c.fragment != nil)
    return nil;
  if (c.port && (c.port.integerValue <= 0 || c.port.integerValue > 65535))
    return nil;

  NSCharacterSet *controls = NSCharacterSet.controlCharacterSet;
  NSString *decoded = raw.stringByRemovingPercentEncoding;
  if (!decoded ||
      [decoded rangeOfCharacterFromSet:controls].location != NSNotFound)
    return nil;
  if (c.percentEncodedUser != nil &&
      (!c.user.length ||
       [c.user rangeOfCharacterFromSet:
                   [NSCharacterSet characterSetWithCharactersInString:@":/\\"]]
               .location != NSNotFound))
    return nil;
  if ([c.host
          rangeOfCharacterFromSet:
              [NSCharacterSet characterSetWithCharactersInString:@"@/\\ ?#"]]
          .location != NSNotFound)
    return nil;

  // A bare SMB server is not a share and can trigger a volume-selection flow.
  NSString *path = c.path;
  if ([path hasPrefix:@"//"] || [path containsString:@"\\"])
    return nil;
  for (NSString *part in [path componentsSeparatedByString:@"/"])
    if ([part isEqual:@"."] || [part isEqual:@".."])
      return nil;
  if ([scheme isEqual:@"smb"] && (path.length < 2 || ![path hasPrefix:@"/"] ||
                                  [path containsString:@"//"]))
    return nil;
  return c.URL;
}

#ifndef VALIDATE_ONLY
static int mountOne(NSURL *url) {
  // Leave both overrides NULL to use the URL's optional username and NetAuth's
  // saved credentials/session. Never collect passwords or prompt for them.
  NSMutableDictionary *options = [@{
    (__bridge NSString *)kNAUIOptionKey : (__bridge NSString *)kNAUIOptionNoUI
  } mutableCopy];
  NSMutableDictionary *mountOptions = [NSMutableDictionary dictionary];
  if ([url.scheme.lowercaseString isEqual:@"smb"] &&
      url.path.pathComponents.count > 2) {
    mountOptions[(__bridge NSString *)kNetFSAllowSubMountsKey] = @YES;
  }
  // Cancel the OS request as well as bounding this process in the server.
  dispatch_semaphore_t done = dispatch_semaphore_create(0);
  AsyncRequestID request = NULL;
  __block int result = ETIMEDOUT;
  int status = NetFSMountURLAsync(
      (__bridge CFURLRef)url, NULL, NULL, NULL,
      (__bridge CFMutableDictionaryRef)options,
      (__bridge CFMutableDictionaryRef)mountOptions, &request,
      dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0),
      ^(int code, AsyncRequestID unused, CFArrayRef mountpoints) {
        result = code;
        dispatch_semaphore_signal(done);
      });
  if (status == 0) {
    if (dispatch_semaphore_wait(
            done, dispatch_time(DISPATCH_TIME_NOW, 7 * NSEC_PER_SEC))) {
      if (request)
        NetFSMountURLCancel(request);
      return ConnectionFailed;
    }
    status = result;
  }
  switch (status) {
  case 0:
    return MountOK;
  case EACCES:
  case EPERM:
  case EAUTH:
  case ENEEDAUTH:
  case ENETFSPWDNEEDSCHANGE:
  case ENETFSPWDPOLICY:
  case ENETFSACCOUNTRESTRICTED:
  case ENETFSNOAUTHMECHSUPP:
    return AuthFailed;
  case EEXIST:
  case EBUSY:
    return AlreadyExistsOrBusy;
  case ETIMEDOUT:
  case ECONNREFUSED:
  case ECONNRESET:
  case EHOSTDOWN:
  case EHOSTUNREACH:
  case ENETUNREACH:
  case ENETDOWN:
  case ENOTCONN:
    return ConnectionFailed;
  default:
    return MountFailed;
  }
}

static int unmountOne(NSString *path) {
  // Use only a currently mounted network volume whose exact root matches the
  // request. The caller separately checks the source URL. Never fall back to a
  // forced eject.
  struct statfs *mounts = NULL;
  int n = getmntinfo(&mounts, MNT_NOWAIT);
  if (n <= 0)
    return MountFailed;
  for (int i = 0; i < n; ++i) {
    if (mounts[i].f_flags & MNT_LOCAL)
      continue;
    const char *type = mounts[i].f_fstypename;
    if (strcmp(type, "smbfs") && strcmp(type, "webdav"))
      continue;
    NSString *actual = [NSString stringWithUTF8String:mounts[i].f_mntonname];
    if (![actual.precomposedStringWithCanonicalMapping
            isEqual:path.precomposedStringWithCanonicalMapping])
      continue;
    NSURL *url = [NSURL fileURLWithPath:actual isDirectory:YES];
    [NSFileManager.defaultManager
        unmountVolumeAtURL:url
                   options:NSFileManagerUnmountWithoutUI
         completionHandler:^(NSError *error) {
           if (!error)
             _exit(MountOK);
           if (([error.domain isEqual:NSCocoaErrorDomain] &&
                error.code == NSFileManagerUnmountBusyError) ||
               ([error.domain isEqual:NSPOSIXErrorDomain] &&
                error.code == EBUSY) ||
               error.userInfo
                   [NSFileManagerUnmountDissentingProcessIdentifierErrorKey])
             _exit(AlreadyExistsOrBusy);
           if ([error.domain isEqual:NSPOSIXErrorDomain] &&
               (error.code == EPERM || error.code == EACCES))
             _exit(AuthFailed);
           _exit(MountFailed);
         }];
    dispatch_main();
  }
  return BadInput;
}
#endif

int main(int argc, const char *argv[]) {
  BOOL unmounting = argc == 2 && !strcmp(argv[1], "unmount");
  if (argc != 1 && !unmounting)
    return BadInput;
  int sink = open("/dev/null", O_WRONLY);
  if (sink < 0 || dup2(sink, STDOUT_FILENO) < 0 ||
      dup2(sink, STDERR_FILENO) < 0)
    return MountFailed;
  if (sink > STDERR_FILENO)
    close(sink);
  @autoreleasepool {
    @try {
      NSString *raw = readLine();
      if (!raw)
        return BadInput;
      if (unmounting) {
        if (!volumeName(raw))
          return BadInput;
#ifdef VALIDATE_ONLY
        return MountOK;
#else
        return unmountOne(raw);
#endif
      }
      NSURL *url = parseURL(raw);
      if (!url)
        return BadInput;
#ifdef VALIDATE_ONLY
      return MountOK;
#else
      return mountOne(url);
#endif
    } @catch (__unused NSException *exception) {
      return MountFailed;
    }
  }
}
