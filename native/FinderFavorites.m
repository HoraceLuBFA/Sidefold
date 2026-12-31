#import <CoreServices/CoreServices.h>
#import <Foundation/Foundation.h>
#import <sys/stat.h>

// Only use existing list item references. Never resolve URLs, mount volumes,
// edit the on-disk archive, insert, move or remove items.
static LSSharedFileListRef list;
static NSString *directory;
static NSSet *managed;

static void record(NSString *result) {
  NSString *path = [directory stringByAppendingPathComponent:@"events.log"];
  NSString *prev = [NSString stringWithContentsOfFile:path
                                             encoding:NSUTF8StringEncoding
                                                error:nil]
                       ?: @"";
  if (prev.length > 48000)
    prev = [prev substringFromIndex:prev.length - 24000];
  NSString *line =
      [NSString stringWithFormat:@"%@ %@ %@\n", prev, [NSDate date], result];
  [line writeToFile:path
         atomically:YES
           encoding:NSUTF8StringEncoding
              error:nil];
}

static NSString *keyFor(id item) {
  if (![item respondsToSelector:@selector(identifier)])
    return nil;
  id uuid = [item valueForKey:@"identifier"];
  return [uuid isKindOfClass:NSUUID.class] ? [uuid UUIDString] : nil;
}
static NSNumber *hidden(id item) {
  return CFBridgingRelease(LSSharedFileListItemCopyProperty(
      (__bridge LSSharedFileListItemRef)item, kLSSharedFileListItemHidden));
}
static void check(BOOL dry) {
  @autoreleasepool {
    NSArray *items =
        CFBridgingRelease(LSSharedFileListCopySnapshot(list, NULL));
    if (!items.count) {
      if (!dry)
        record(@"Empty snapshot; waiting");
      else
        puts("No items");
      return;
    }
    NSUInteger matched = 0, found = 0, changed = 0, errors = 0;
    for (id item in items) {
      NSString *key = keyFor(item);
      if (!key || ![managed containsObject:key])
        continue;
      matched++;
      if (![hidden(item) isEqual:@YES])
        continue;
      found++;
      if (dry)
        continue;
      OSStatus code = LSSharedFileListItemSetProperty(
          (__bridge LSSharedFileListItemRef)item, kLSSharedFileListItemHidden,
          kCFBooleanFalse);
      if (code == noErr)
        changed++;
      else
        errors++;
    }
    NSString *result = [NSString
        stringWithFormat:@"total=%lu matched=%lu hidden=%lu set=%lu failed=%lu",
                         (unsigned long)items.count, (unsigned long)matched,
                         (unsigned long)found, (unsigned long)changed,
                         (unsigned long)errors];
    if (dry)
      puts(result.UTF8String);
    else if (found || (managed.count && !matched))
      record(result);
  }
}
int main(int argc, const char *argv[]) {
  @autoreleasepool {
    umask(0077);
    directory = NSProcessInfo.processInfo.environment[@"SIDEFOLD_HOME"];
    if (!directory.length)
      directory = [[[NSBundle mainBundle] executablePath]
          stringByDeletingLastPathComponent];
    NSArray *keys = [NSArray
        arrayWithContentsOfFile:
            [directory stringByAppendingPathComponent:@"managed.plist"]];
    if (!keys)
      return 2;
    managed = [NSSet setWithArray:keys];
    list = LSSharedFileListCreate(NULL, kLSSharedFileListFavoriteItems, NULL);
    if (!list)
      return 3;
    if (argc == 2 && !strcmp(argv[1], "--status")) {
      check(YES);
      return 0;
    }
    if (argc != 2 || strcmp(argv[1], "--repair"))
      return 2;
    check(NO);
  }
  return 0;
}
