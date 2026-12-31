#import <AppKit/AppKit.h>
#import <unistd.h>

// Menu bar companion. Finder communication remains in separate, short-lived
// helpers.
static NSURL *engine(void) {
  return [NSBundle.mainBundle.resourceURL
      URLByAppendingPathComponent:@"engine/sidefold"];
}

static NSString *localized(NSString *zh, NSString *en) {
  return [NSLocale.preferredLanguages.firstObject hasPrefix:@"zh"] ? zh : en;
}

@interface Menu : NSObject <NSApplicationDelegate>
@property(strong) NSStatusItem *item;
@property(strong) NSTask *worker;
@property BOOL quitting;
@end

@implementation Menu

- (void)fail {
  if (self.quitting)
    return;
  NSAlert *alert = NSAlert.new;
  alert.messageText =
      localized(@"Sidefold 未能启动", @"Sidefold could not start");
  alert.informativeText = localized(
      @"请检查安装文件和当前用户的目录权限。可运行 doctor 查看本机组件状态。",
      @"Check the app bundle and user folder permissions. Run doctor to check "
      @"the local helpers.");
  [alert runModal];
}

- (void)openPanel:(id)sender {
  NSTask *task = NSTask.new;
  task.executableURL = engine();
  BOOL start = !self.worker.running;
  task.arguments = @[ start ? @"desktop" : @"open" ];
  task.terminationHandler = ^(NSTask *current) {
    if (current.terminationStatus != 0) {
      dispatch_async(dispatch_get_main_queue(), ^{
        [self fail];
      });
    }
  };
  if (![task launchAndReturnError:nil]) {
    [self fail];
    return;
  }
  if (start)
    self.worker = task;
}

- (void)copyConfig:(id)sender {
  NSDictionary *config = @{
    @"mcpServers" : @{
      @"sidefold" : @{
        @"command" : NSBundle.mainBundle.executablePath,
        @"args" : @[ @"mcp" ]
      }
    }
  };
  NSData *data = [NSJSONSerialization
      dataWithJSONObject:config
                 options:NSJSONWritingPrettyPrinted |
                         NSJSONWritingWithoutEscapingSlashes
                   error:nil];
  if (!data)
    return;
  NSPasteboard *board = NSPasteboard.generalPasteboard;
  [board clearContents];
  [board setString:[[NSString alloc] initWithData:data
                                         encoding:NSUTF8StringEncoding]
           forType:NSPasteboardTypeString];
  [sender setTitle:localized(@"已复制只读 MCP 配置",
                             @"Read-only MCP configuration copied")];
  dispatch_after(dispatch_time(DISPATCH_TIME_NOW, 2 * NSEC_PER_SEC),
                 dispatch_get_main_queue(), ^{
                   [sender
                       setTitle:localized(@"复制只读 MCP 配置",
                                          @"Copy read-only MCP configuration")];
                 });
}

- (void)applicationDidFinishLaunching:(NSNotification *)note {
  self.item = [NSStatusBar.systemStatusBar
      statusItemWithLength:NSVariableStatusItemLength];
  self.item.button.image = [NSImage imageWithSystemSymbolName:@"sidebar.left"
                                     accessibilityDescription:@"Sidefold"];
  self.item.button.toolTip = @"Sidefold";
  NSMenu *menu = NSMenu.new;
  NSMenuItem *open =
      [menu addItemWithTitle:localized(@"打开 Sidefold", @"Open Sidefold")
                      action:@selector(openPanel:)
               keyEquivalent:@"o"];
  open.target = self;
  NSMenuItem *config =
      [menu addItemWithTitle:localized(@"复制只读 MCP 配置",
                                       @"Copy read-only MCP configuration")
                      action:@selector(copyConfig:)
               keyEquivalent:@""];
  config.target = self;
  [menu addItem:NSMenuItem.separatorItem];
  [menu addItemWithTitle:localized(@"退出 Sidefold", @"Quit Sidefold")
                  action:@selector(terminate:)
           keyEquivalent:@"q"];
  self.item.menu = menu;
  [self openPanel:nil];
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)app
                    hasVisibleWindows:(BOOL)flag {
  [self openPanel:nil];
  return YES;
}

- (void)applicationWillTerminate:(NSNotification *)note {
  self.quitting = YES;
  if (self.worker.running)
    [self.worker terminate];
}
@end

int main(int argc, const char *argv[]) {
  @autoreleasepool {
    if (argc > 1) {
      NSString *action = [NSString stringWithUTF8String:argv[1]];
      if ([@[
            @"mcp", @"doctor", @"open", @"list", @"serve", @"demo",
            @"--version", @"--help", @"-h"
          ] containsObject:action]) {
        NSURL *path = engine();
        execv(path.fileSystemRepresentation, (char *const *)argv);
        return 1;
      }
    }
    NSApplication *app = NSApplication.sharedApplication;
    [app setActivationPolicy:NSApplicationActivationPolicyAccessory];
    Menu *delegate = Menu.new;
    app.delegate = delegate;
    [app run];
    return 0;
  }
}
