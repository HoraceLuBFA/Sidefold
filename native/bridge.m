#import <CoreServices/CoreServices.h>
#import <Foundation/Foundation.h>
#include <fcntl.h>
#include <sys/mount.h>
#include <unistd.h>
@interface NSObject (FavoriteAPI)
- (BOOL)updateItem:(id)obj error:(NSError **)error;
- (instancetype)initWithBookmarkData:(NSData *)data;
- (instancetype)initWithName:(NSString *)name
                bookmarkData:(NSData *)data
                  properties:(NSDictionary *)props;
- (BOOL)insertItem:(id)item atIndex:(NSUInteger)index error:(NSError **)error;
@end
static void fail(NSString *msg) {
  fprintf(stderr, "%s\n", msg.UTF8String);
  exit(1);
}
static void stale(NSString *msg) {
  // The native mutation was never attempted. Do not undo another writer.
  fprintf(stderr, "%s\n", msg.UTF8String);
  exit(3);
}
static NSString *uid(id it) {
  return [[it valueForKey:@"identifier"] UUIDString];
}
static NSData *mark(id it) { return [it valueForKeyPath:@"bookmark.data"]; }
static void output(id obj) {
  NSData *buf = [NSJSONSerialization dataWithJSONObject:obj
                                                options:0
                                                  error:nil];
  if (!buf)
    fail(@"读取收藏失败");
  [[NSFileHandle fileHandleWithStandardOutput] writeData:buf];
}
// Same executable and launch chain as ItemMove. No bookmark resolution,
// directory enumeration, data reads or writes. Never run this while polling.
static void checkAccess(NSString *path) {
  if (![path isKindOfClass:NSString.class] || ![path hasPrefix:@"/Volumes/"] ||
      [path rangeOfCharacterFromSet:NSCharacterSet.controlCharacterSet].length)
    fail(@"请核对共享路径。");
  for (NSString *part in [[path substringFromIndex:9] componentsSeparatedByString:@"/"])
    if (!part.length || [part isEqual:@"."] || [part isEqual:@".."])
      fail(@"请核对共享路径。");
  struct statfs *mounts = NULL;
  int count = getmntinfo(&mounts, MNT_NOWAIT);
  for (int i = 0; i < count; ++i) {
    struct statfs source = mounts[i];
    if (strcmp(source.f_fstypename, "smbfs") && strcmp(source.f_fstypename, "webdav"))
      continue;
    NSString *root = [NSString stringWithUTF8String:source.f_mntonname];
    if (!root || root.pathComponents.count != 3 ||
        (![path isEqual:root] && ![path hasPrefix:[root stringByAppendingString:@"/"]]))
      continue;
    int fd = open(path.fileSystemRepresentation,
                  O_RDONLY | O_DIRECTORY | O_NOFOLLOW_ANY | O_CLOEXEC | O_NONBLOCK);
    if (fd < 0) {
      if (errno == EPERM || errno == EACCES)
        fail(@"读取被拒绝。请核对系统设置中的“文件与文件夹”及共享账户权限。");
      fail(@"目录暂时不可访问，请核对路径、符号链接和挂载状态。");
    }
    struct statfs actual;
    BOOL same = fstatfs(fd, &actual) == 0 &&
                !memcmp(&source.f_fsid, &actual.f_fsid, sizeof(fsid_t));
    close(fd);
    if (!same)
      fail(@"挂载点已变化，请刷新。");
    output(@{@"readable" : @YES});
    return;
  }
  fail(@"请先确认网络共享已挂载。");
}
static void run(void) {
  NSDictionary *q = [NSJSONSerialization
      JSONObjectWithData:[[NSFileHandle fileHandleWithStandardInput]
                             readDataToEndOfFile]
                 options:0
                   error:nil];
  NSString *op = q[@"op"];
  if ([op isEqual:@"checkAccess"]) {
    checkAccess(q[@"path"]);
    return;
  }
  if ([op isEqual:@"make"]) {
    NSString *path = q[@"path"];
    BOOL dir = NO;
    if (![path isAbsolutePath] ||
        ![[NSFileManager defaultManager] fileExistsAtPath:path
                                              isDirectory:&dir] ||
        !dir)
      fail(@"目标文件夹不可用。请检查路径、权限或磁盘连接。");
    NSURL *url = [NSURL fileURLWithPath:path isDirectory:YES];
    NSError *err = nil;
    NSData *data = [url bookmarkDataWithOptions:0
                 includingResourceValuesForKeys:@[
                   NSURLNameKey, NSURLLocalizedNameKey, NSURLIsDirectoryKey
                 ]
                                  relativeToURL:nil
                                          error:&err];
    if (!data)
      fail(@"创建书签失败，请确认有权访问这个目录。");
    output(@{@"data" : [data base64EncodedStringWithOptions:0]});
    return;
  }
  LSSharedFileListRef l =
      LSSharedFileListCreate(NULL, kLSSharedFileListFavoriteItems, NULL);
  if (!l)
    fail(@"访达收藏服务不可用");
  NSArray *items = CFBridgingRelease(LSSharedFileListCopySnapshot(l, NULL));
  if (!items)
    fail(@"访达当前无法提供收藏列表。");
  id list = (__bridge id)l;
  if ([op isEqual:@"insert"] || [op isEqual:@"remove"] ||
      [op isEqual:@"move"]) {
    NSMutableArray *order = [NSMutableArray array];
    for (id it in items)
      [order addObject:uid(it)];
    if (![order isEqual:q[@"order"]])
      stale(@"边栏顺序已改变，请刷新后重试。");
    if ([op isEqual:@"remove"] || [op isEqual:@"move"]) {
      NSUInteger index = [order indexOfObject:q[@"id"]];
      if (index == NSNotFound)
        fail(@"收藏已移除。");
      id item = items[index];
      if (![[mark(item) base64EncodedStringWithOptions:0] isEqual:q[@"old"]])
        stale(@"收藏目标已改变，请重新选择。");
      if ([op isEqual:@"move"]) {
        NSDictionary *props = [item valueForKey:@"properties"];
        if ([props[@"com.apple.LSSharedFileList.SpecialItemIdentifier"] length])
          stale(@"请保留访达系统入口的位置。");
        LSSharedFileListItemRef anchor = kLSSharedFileListItemBeforeFirst;
        if ([q[@"after"] length]) {
          NSUInteger i = [order indexOfObject:q[@"after"]];
          if (i == NSNotFound || i == index)
            fail(@"目标位置已变化，请刷新后重试。");
          anchor = (__bridge LSSharedFileListItemRef)items[i];
        }
        OSStatus status = LSSharedFileListItemMove(
            l, (__bridge LSSharedFileListItemRef)item, anchor);
        if (status != noErr) {
          // Distinguish a refused move from a stale snapshot or missing item.
          fprintf(stderr, "访达拒绝移动该收藏（OSStatus %d）。\n", (int)status);
          exit(2);
        }
        output(@{@"ok" : @YES});
        return;
      }
      OSStatus status =
          LSSharedFileListItemRemove(l, (__bridge LSSharedFileListItemRef)item);
      if (status != noErr)
        fail(@"访达未能移除该收藏。");
      output(@{@"ok" : @YES});
      return;
    }
    NSUInteger index = [q[@"index"] unsignedIntegerValue];
    NSData *data = [[NSData alloc] initWithBase64EncodedString:q[@"data"]
                                                       options:0];
    if (index > items.count || !data.length)
      fail(@"插入位置或书签无效。");
    NSDictionary *props = @{};
    if ([q[@"props"] length]) {
      NSData *saved = [[NSData alloc] initWithBase64EncodedString:q[@"props"]
                                                          options:0];
      props = [NSPropertyListSerialization propertyListWithData:saved
                                                        options:0
                                                         format:NULL
                                                          error:nil];
      if (![props isKindOfClass:NSDictionary.class])
        fail(@"原收藏属性无效。");
    }
    if (items.count == 0) {
      // No prototype object exists in an empty Favorites list.
      NSURL *url = [NSURL
          URLByResolvingBookmarkData:data
                             options:(NSURLBookmarkResolutionWithoutUI |
                                      NSURLBookmarkResolutionWithoutMounting)
                       relativeToURL:nil
                 bookmarkDataIsStale:NULL
                               error:NULL];
      if (!url.isFileURL)
        fail(@"请先连接收藏所在设备。");
      id first = CFBridgingRelease(LSSharedFileListInsertItemURL(
          l, kLSSharedFileListItemBeforeFirst, NULL, NULL,
          (__bridge CFURLRef)url, (__bridge CFDictionaryRef)props, NULL));
      if (!first || !uid(first))
        fail(@"添加首个收藏失败，请检查访问权限。");
      output(@{@"id" : uid(first)});
      return;
    }
    Class cls = [items[0] class];
    if (![cls instancesRespondToSelector:
                  @selector(initWithName:bookmarkData:properties:)] ||
        ![list respondsToSelector:@selector(insertItem:atIndex:error:)])
      fail(@"当前系统缺少收藏插入接口。");
    id item = [[cls alloc] initWithName:nil bookmarkData:data properties:props];
    NSError *err = nil;
    if (!item || ![list insertItem:item atIndex:index error:&err])
      fail(@"访达未能添加该收藏，请检查路径。");
    output(@{@"id" : uid(item)});
    return;
  }
  NSMutableArray *rows = [NSMutableArray array];
  for (id it in items) {
    NSString *key = uid(it);
    if ([op isEqual:@"list"]) {
      NSData *data = mark(it);
      if (!key || !data)
        fail(@"当前系统的收藏格式不受支持，已停止读取。");
      NSDictionary *props = [it valueForKey:@"properties"];
      NSData *saved = [NSPropertyListSerialization
          dataWithPropertyList:props ?: @{}
                        format:NSPropertyListBinaryFormat_v1_0
                       options:0
                         error:nil];
      [rows addObject:@{
        @"id" : key,
        @"props" : [saved base64EncodedStringWithOptions:0] ?: @"",
        @"data" : [data base64EncodedStringWithOptions:0],
        @"hidden" :
            @([props[@"com.apple.LSSharedFileList.ItemIsHidden"] boolValue]),
        @"special" : props[@"com.apple.LSSharedFileList.SpecialItemIdentifier"]
            ?: @""
      }];
    } else if ([op isEqual:@"update"] && [key isEqual:q[@"id"]]) {
      NSData *old = [[NSData alloc] initWithBase64EncodedString:q[@"old"]
                                                        options:0];
      NSData *data = [[NSData alloc] initWithBase64EncodedString:q[@"new"]
                                                         options:0];
      if (![old isEqual:mark(it)])
        fail(@"该收藏刚被修改，请刷新后重试。");
      if (!data.length ||
          ![list respondsToSelector:@selector(updateItem:error:)] ||
          ![it respondsToSelector:NSSelectorFromString(@"setBookmark:")])
        fail(@"系统暂不支持编辑，请保持现有收藏。");
      Class c = [[it valueForKey:@"bookmark"] class];
      id bookmark = [[c alloc] initWithBookmarkData:data];
      if (!bookmark)
        fail(@"目标书签无效。");
      [it setValue:bookmark forKey:@"bookmark"];
      NSError *err = nil;
      if (![list updateItem:it error:&err])
        fail([NSString
            stringWithFormat:@"访达拒绝更改（%ld）。", (long)err.code]);
      output(@{@"ok" : @YES});
      return;
    }
  }
  if (![op isEqual:@"list"])
    fail(@"收藏已移除，请刷新列表。");
  output(rows);
}
int main(void) {
  @autoreleasepool {
    @try {
      run();
    } @catch (NSException *e) {
      fail(@"当前系统接口不兼容，请暂停编辑。");
    }
  }
  return 0;
}
