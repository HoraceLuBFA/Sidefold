#import <AppKit/AppKit.h>
#import <stdio.h>
#import <string.h>

static int errorMessage(const char *message) {
  fprintf(stderr, "%s\n", message);
  return 1;
}

// Reject aliases to files, packages and apps as well as non-file URLs.
static BOOL isFolder(NSURL *input) {
  if (!input.isFileURL || ![input.path hasPrefix:@"/"])
    return NO;
  NSURL *url = input.URLByResolvingSymlinksInPath;
  if ([url.pathExtension caseInsensitiveCompare:@"app"] == NSOrderedSame)
    return NO;
  NSDictionary *values = [url resourceValuesForKeys:@[
    NSURLIsDirectoryKey, NSURLIsApplicationKey, NSURLIsPackageKey
  ]
                                              error:nil];
  return [values[NSURLIsDirectoryKey] isEqual:@YES] &&
         ![values[NSURLIsApplicationKey] isEqual:@YES] &&
         ![values[NSURLIsPackageKey] isEqual:@YES];
}

static int chooseFolder(void) {
  NSApplication *app = NSApplication.sharedApplication;
  [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
  [app finishLaunching];

  NSOpenPanel *panel = NSOpenPanel.openPanel;
  panel.title = @"访达收藏管理";
  panel.message = @"为 Sidefold 选择一个文件夹";
  panel.prompt = @"选择文件夹";
  panel.canChooseDirectories = YES;
  panel.canChooseFiles = NO;
  panel.allowsMultipleSelection = NO;
  panel.canCreateDirectories = YES;
  panel.resolvesAliases = YES;
  panel.treatsFilePackagesAsDirectories = NO;
  panel.level = NSFloatingWindowLevel;
  [app activateIgnoringOtherApps:YES];

  NSModalResponse result = [panel runModal];
  if (result == NSModalResponseCancel)
    return 0;
  if (result != NSModalResponseOK || panel.URLs.count != 1 ||
      !isFolder(panel.URL)) {
    return errorMessage("请选择可访问的普通文件夹。");
  }
  NSData *bytes = [panel.URL.path dataUsingEncoding:NSUTF8StringEncoding];
  if (!bytes.length ||
      fwrite(bytes.bytes, 1, bytes.length, stdout) != bytes.length ||
      fflush(stdout) != 0) {
    return errorMessage("读取所选文件夹路径失败。");
  }
  return 0;
}

static int revealFolder(const char *argument) {
  NSString *path = [NSString stringWithUTF8String:argument];
  if (![path hasPrefix:@"/"] || [path hasPrefix:@"//"]) {
    return errorMessage("请提供绝对路径。");
  }
  NSURL *url = [NSURL fileURLWithPath:path isDirectory:YES];
  if (!isFolder(url))
    return errorMessage("请检查文件夹路径、磁盘连接和访问权限。");
  if (![NSWorkspace.sharedWorkspace selectFile:url.path
                      inFileViewerRootedAtPath:@""]) {
    return errorMessage("访达未能选中该文件夹。");
  }
  return 0;
}

int main(int argc, const char *argv[]) {
  @autoreleasepool {
    @try {
      if (argc == 2 && !strcmp(argv[1], "choose"))
        return chooseFolder();
      if (argc == 3 && !strcmp(argv[1], "reveal"))
        return revealFolder(argv[2]);
      return errorMessage(
          "FolderPicker choose | FolderPicker reveal /absolute/folder");
    } @catch (NSException *exception) {
      return errorMessage("访达文件夹操作失败。");
    }
  }
}
