#define _GNU_SOURCE
#include <fcntl.h>
#include <string.h>
#include <arpa/inet.h>
#include <errno.h>
#include <linux/audit.h>
#include <linux/filter.h>
#include <linux/seccomp.h>
#include <poll.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/socket.h>
#include <sys/un.h>
static const char *allowed_tmp;
static int denyport[65536];
#include <sys/syscall.h>
#include <sys/uio.h>
#include <sys/wait.h>
#include <unistd.h>
#define WATCH(n) BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K, SYS_##n,0,1), BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_USER_NOTIF)
static int readmem(int pid, unsigned long ptr, void *out, size_t n) {
 struct iovec lv={out,n}, rv={(void*)ptr,n};
 return process_vm_readv(pid,&lv,1,&rv,1,0)==(ssize_t)n;
}
static int local(int pid,unsigned long ptr,unsigned long len) {
 union { struct sockaddr_un un; struct sockaddr sa; struct sockaddr_in v4; struct sockaddr_in6 v6; } a;
 if(!ptr) return 1;
 if(len<sizeof(sa_family_t) || !readmem(pid,ptr,&a,sizeof(sa_family_t))) return 0;
 if(a.sa.sa_family==AF_UNIX) {
   size_t offset=offsetof(struct sockaddr_un,sun_path);
   if(len<=offset || len>sizeof(a.un) || !readmem(pid,ptr,&a.un,len)) return 0;
   size_t root=strlen(allowed_tmp);
   return root>0 && len>offset+root && !memcmp(a.un.sun_path,allowed_tmp,root) &&
       a.un.sun_path[root]=='/';
 }
 if(a.sa.sa_family==AF_UNSPEC || a.sa.sa_family==AF_NETLINK) return 1;
 if(a.sa.sa_family==AF_INET) return len>=sizeof(a.v4) && readmem(pid,ptr,&a,sizeof(a.v4)) && (ntohl(a.v4.sin_addr.s_addr)>>24)==127 && !denyport[ntohs(a.v4.sin_port)];
 if(a.sa.sa_family==AF_INET6) return len>=sizeof(a.v6) && readmem(pid,ptr,&a,sizeof(a.v6)) && IN6_IS_ADDR_LOOPBACK(&a.v6.sin6_addr) && !denyport[ntohs(a.v6.sin6_port)];
 return 0;
}
int main(int argc,char **argv) {
 if(argc<2) return 2;
 allowed_tmp=getenv("TMPDIR");
 if(!allowed_tmp || strncmp(allowed_tmp,"/tmp/masiha-",12)!=0) return 2;
 const char *pre=getenv("STAGING_DENY_PORTS");
 if(!pre) return 2;
 for(int k=1;k<1024;k++) denyport[k]=1;
 while(*pre) {
   char *end; long port=strtol(pre,&end,10);
   if(end==pre || port<1 || port>65535) return 2;
   denyport[port]=1; pre=end;
 }
 denyport[3306]=denyport[5900]=denyport[6080]=denyport[9222]=1;
 int channel[2];
 if(socketpair(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC,0,channel)) return 2;
 pid_t child=fork();
 if(child==0) {
  close(channel[0]);
  struct sock_filter filter[]={BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,arch)),
   BPF_JUMP(BPF_JMP|BPF_JEQ|BPF_K,AUDIT_ARCH_X86_64,1,0),BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
   BPF_STMT(BPF_LD|BPF_W|BPF_ABS,offsetof(struct seccomp_data,nr)),
   BPF_JUMP(BPF_JMP|BPF_JGE|BPF_K,0x40000000,0,1),BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_KILL_PROCESS),
   WATCH(connect), WATCH(bind), WATCH(sendto), WATCH(socket), WATCH(io_uring_setup),
   BPF_STMT(BPF_RET|BPF_K,SECCOMP_RET_ALLOW)};
  struct sock_fprog prog={sizeof(filter)/sizeof(*filter),filter};
  if(prctl(PR_SET_NO_NEW_PRIVS,1,0,0,0)) _exit(2);
  int fd=syscall(SYS_seccomp,SECCOMP_SET_MODE_FILTER,SECCOMP_FILTER_FLAG_NEW_LISTENER,&prog);
  if(fd<0) { perror("seccomp"); _exit(2); }
  char byte='x', control[CMSG_SPACE(sizeof(int))];
  struct iovec iov={&byte,1};
  struct msghdr m={.msg_iov=&iov,.msg_iovlen=1,.msg_control=control,.msg_controllen=sizeof(control)};
  struct cmsghdr *c=CMSG_FIRSTHDR(&m); c->cmsg_level=SOL_SOCKET;c->cmsg_type=SCM_RIGHTS;c->cmsg_len=CMSG_LEN(sizeof(int));
  memcpy(CMSG_DATA(c),&fd,sizeof(fd));
  if(sendmsg(channel[1],&m,0)!=1) _exit(2);
  char ready; if(read(channel[1], &ready, 1)!=1) _exit(2);
  close(fd); close(channel[1]); execvp(argv[1],argv+1); perror("exec"); _exit(2);
 }
 if(child<0) return 2;
 close(channel[1]);
 char byte, control[CMSG_SPACE(sizeof(int))];
 struct iovec iov={&byte,1};
 struct msghdr m={.msg_iov=&iov,.msg_iovlen=1,.msg_control=control,.msg_controllen=sizeof(control)};
 if(recvmsg(channel[0],&m,0)!=1 || !CMSG_FIRSTHDR(&m)) return 2;
 int fd, pidfd=syscall(SYS_pidfd_open,child,0);
 memcpy(&fd,CMSG_DATA(CMSG_FIRSTHDR(&m)),sizeof(fd));
 if(write(channel[0],"x",1)!=1) return 2;
 close(channel[0]);
 struct pollfd p[2]={{fd,POLLIN,0},{pidfd,POLLIN,0}};
 unsigned blocks=0;
 while(poll(p,2,-1)>0 && !(p[1].revents&POLLIN)) {
  if(p[1].revents || !(p[0].revents&POLLIN)) break;
  struct seccomp_notif n={0}; struct seccomp_notif_resp r={0};
  if(ioctl(fd,SECCOMP_IOCTL_NOTIF_RECV,&n)) continue;
  unsigned long long *a=n.data.args;
  int ok=0;
  switch(n.data.nr) {
   case SYS_connect: case SYS_bind: ok=local(n.pid,a[1],a[2]); break;
   case SYS_sendto: ok=local(n.pid,a[4],a[5]); break;
   case SYS_sendmsg: { struct msghdr m;
    ok=readmem(n.pid,a[1],&m,sizeof(m)) && local(n.pid,(unsigned long)m.msg_name,m.msg_namelen); break; }
   case SYS_sendmmsg:
    ok=a[2]<=1024;
    for(unsigned i=0;ok && i<a[2];i++) { struct mmsghdr m;
     ok=readmem(n.pid,a[1]+i*sizeof(m),&m,sizeof(m)) && local(n.pid,(unsigned long)m.msg_hdr.msg_name,m.msg_hdr.msg_namelen); }
    break;
   case SYS_socket: ok=(a[0]==AF_UNIX || a[0]==AF_NETLINK || ((a[0]==AF_INET || a[0]==AF_INET6) && ((a[1]&15)==SOCK_STREAM))); break;
  }
  r.id=n.id;
  if(ok) r.flags=SECCOMP_USER_NOTIF_FLAG_CONTINUE;
  else { blocks++; fprintf(stderr,"denied pid=%d syscall=%d a0=%llu\n",n.pid,n.data.nr,a[0]); r.error=-EACCES; }
  ioctl(fd,SECCOMP_IOCTL_NOTIF_SEND,&r);
 }
 int status;
 waitpid(child,&status,0);
 fprintf(stderr,"Kernel network filter denied %u operations\n",blocks);
 return WIFEXITED(status)?WEXITSTATUS(status):128+WTERMSIG(status);
}
