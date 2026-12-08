// CoreDevice socket bootstrap adapted from ipbtools/ipb (MIT, 2026 Borealin
// and ipbtools contributors). Touch report layout follows pymobiledevice3's
// hid_service.py (LGPL-3.0); this independent transport uses the documented
// wire layout, not library code. Live-tested on the wired M5 iPad / iPadOS 27.
#import <Foundation/Foundation.h>
#import <xpc/xpc.h>
#include <uuid/uuid.h>
#include <signal.h>
#include <unistd.h>
#include <mach/mach_time.h>
#include <time.h>
#include <stdatomic.h>
typedef struct OS_xpc_remote_connection *Remote;
extern void _coredevice_xpc_add_bundle(NSBundle *);
extern void _coredevice_xpc_init_services(void);
extern Remote xpc_remote_connection_create_with_connected_fd(int,dispatch_queue_t,uint64_t,uint64_t);
extern void xpc_remote_connection_set_event_handler(Remote,xpc_handler_t);
extern void xpc_remote_connection_activate(Remote);
extern void xpc_remote_connection_cancel(Remote);
extern void xpc_remote_connection_send_message(Remote,xpc_object_t);
static volatile sig_atomic_t stopped=0;
static _Atomic int connectionFailed=0;
static void stop(int s){stopped=1;}
static void timeout(int s){_exit(5);}
static const char *feature="com.apple.coredevice.feature.remote.universalhidservice";
static void sendContacts(Remote remote,NSArray *contacts,BOOL releaseAll){
    uint8_t bytes[58]={0}; bytes[0]=9;bytes[1]=(uint8_t)contacts.count;bytes[2]=5;bytes[40]=2;
    NSUInteger i=0;
    for(NSDictionary *c in contacts){
        uint16_t x=[c[@"x"] unsignedShortValue],y=[c[@"y"] unsignedShortValue];
        NSUInteger o=3+5*i++;bytes[o]=[c[@"id"] intValue]|(!releaseAll&&[c[@"touching"] boolValue]?0xc0:0);
        memcpy(bytes+o+1,&x,2);memcpy(bytes+o+3,&y,2);
    }
    struct timespec ts;clock_gettime(CLOCK_MONOTONIC_RAW,&ts);
    uint64_t stamp=(uint64_t)ts.tv_sec*1000000000ULL+ts.tv_nsec;memcpy(bytes+44,&stamp,6);
    xpc_object_t m=xpc_dictionary_create_empty(),p=xpc_dictionary_create_empty(),s=xpc_dictionary_create_empty();
    xpc_dictionary_set_string(m,"featureIdentifier",feature);xpc_dictionary_set_string(m,"messageType","Request");
    xpc_dictionary_set_data(s,"_0",bytes,sizeof(bytes));xpc_dictionary_set_uint64(s,"_1",257);
    xpc_dictionary_set_value(p,"send",s);xpc_dictionary_set_value(m,"payload",p);
    xpc_remote_connection_send_message(remote,m);
    xpc_release(s);xpc_release(p);xpc_release(m);
}
int main(int argc,const char **argv){@autoreleasepool{
    if(argc!=3)return 2;
    NSArray *frames=[NSJSONSerialization JSONObjectWithData:[NSData dataWithContentsOfFile:@(argv[2])] options:0 error:nil];
    if(![frames isKindOfClass:NSArray.class]||frames.count>1500||frames.count<2)return 2;
    double last=-1;
    for(NSDictionary *f in frames){
        double t=[f[@"at_ms"] doubleValue];NSArray *cs=f[@"contacts"];
        if(t<0||t>10000||t<=last||![cs isKindOfClass:NSArray.class]||cs.count>5)return 2;
        NSMutableSet *ids=[NSMutableSet set];
        for(NSDictionary *c in cs){int ident=[c[@"id"] intValue];double x=[c[@"x"] doubleValue],y=[c[@"y"] doubleValue];
            if(ident<0||ident>4||[ids containsObject:@(ident)]||!isfinite(x)||!isfinite(y)||x<0||y<0||x>65535||y>65535)return 2;[ids addObject:@(ident)];}
        last=t;
    }
    signal(SIGTERM,stop);signal(SIGINT,stop);signal(SIGALRM,timeout);alarm(25);
    _coredevice_xpc_add_bundle([NSBundle bundleWithPath:@"/Library/Developer/PrivateFrameworks/CoreDevice.framework"]);
    _coredevice_xpc_init_services();
    dispatch_queue_t queue=dispatch_queue_create("pilot.touch",DISPATCH_QUEUE_SERIAL);
    xpc_connection_t connection=xpc_connection_create("com.apple.CoreDevice.CoreDeviceService",queue);
    xpc_connection_set_event_handler(connection,^(xpc_object_t e){});xpc_connection_resume(connection);
    xpc_object_t msg=xpc_dictionary_create_empty(),input=xpc_dictionary_create_empty(),v=xpc_dictionary_create_empty(),a=xpc_array_create_empty();
    xpc_dictionary_set_string(input,"featureIdentifier",feature);
    xpc_dictionary_set_string(msg,"CoreDevice.actionIdentifier","com.apple.coredevice.action.createservicesocket");
    xpc_dictionary_set_string(msg,"CoreDevice.deviceIdentifier",argv[1]);xpc_dictionary_set_value(msg,"CoreDevice.input",input);
    xpc_array_append_value(a,xpc_uint64_create(636));xpc_array_append_value(a,xpc_uint64_create(3));
    xpc_dictionary_set_value(v,"components",a);xpc_dictionary_set_int64(v,"originalComponentsCount",2);xpc_dictionary_set_string(v,"stringValue","636.3");
    xpc_dictionary_set_value(msg,"CoreDevice.coreDeviceVersion",v);xpc_dictionary_set_int64(msg,"CoreDevice.CoreDeviceDDIProtocolVersion",1);
    uuid_t id;char text[37];uuid_generate(id);uuid_unparse_upper(id,text);xpc_dictionary_set_string(msg,"CoreDevice.invocationIdentifier",text);
    xpc_object_t reply=xpc_connection_send_message_with_reply_sync(connection,msg);
    xpc_object_t output=reply?xpc_dictionary_get_dictionary(reply,"CoreDevice.output"):NULL;
    if(!output){fprintf(stderr,"CoreDevice did not grant a service socket.\n");return 3;}
    int fd=xpc_dictionary_dup_fd(output,"fileDescriptor");if(fd<0)return 3;
    Remote remote=xpc_remote_connection_create_with_connected_fd(fd,queue,xpc_dictionary_get_uint64(output,"remoteXPCVersionFlags"),0);
    if(!remote)return 3;
    xpc_remote_connection_set_event_handler(remote,^(xpc_object_t e){if(xpc_get_type(e)==XPC_TYPE_ERROR)atomic_store(&connectionFailed,1);});
    xpc_remote_connection_activate(remote);
    // The first message can be queued during CoreDevice socket setup. Prime
    // with a neutral report before starting the timed contact sequence, so a
    // short first tap is not collapsed into its release. No finger is down.
    sendContacts(remote,@[],YES);usleep(200000);
    NSArray *active=@[];double start=NSProcessInfo.processInfo.systemUptime;
    for(NSDictionary *f in frames){
        double target=start+[f[@"at_ms"] doubleValue]/1000;
        while(!stopped&&!atomic_load(&connectionFailed)&&NSProcessInfo.processInfo.systemUptime<target)usleep(1000);
        if(stopped||atomic_load(&connectionFailed))break;
        sendContacts(remote,f[@"contacts"],NO);active=f[@"contacts"];
    }
    sendContacts(remote,active,YES);usleep(150000);
    xpc_remote_connection_cancel(remote);close(fd);xpc_connection_cancel(connection);
    return stopped?4:atomic_load(&connectionFailed)?1:0;
}}
