#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
本地信息收集工具（Windows ）
"""

import os
import sys
import time
import socket
import platform
import datetime

try:
    import psutil
except ImportError:
    print("[!] 请先安装依赖: pip install psutil")
    sys.exit(1)


class LocalInfoCollector:
    def __init__(self):
        self.timestamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.info = {}      #总字典，用来存放所有采集结果

    def _safe(self, func, default=None):
        try:
            return func()
        except Exception:
            return default

    def _format_bytes(self, value):
        for unit in ["B", "KB", "MB", "GB", "TB"]:
            if value < 1024:
                return f"{value:.2f} {unit}"
            value /= 1024
        return f"{value:.2f} PB"

    # lambda x: x.get(key, 0) 临时函数 ，对于每个元素 x，取出字段 key 对应的值；若该字段不存在，则返回默认值 0
    # reverse=True 表示降序排列
    def _top_n(self, items, key, n=5):
        return sorted(items, key=lambda x: x.get(key, 0), reverse=True)[:n]
    #sorted 返回一个全新的排序后的列表，不修改原始的 items 列表

    def collect_all(self):
        print("[*] 开始收集本地信息...")
        # CPU 占用率统计通常需要一个“采样前置初始化”，先调用一次，后面再取进程 CPU 值会更合理
        psutil.cpu_percent(interval=0.3)

        self.info = {
            "timestamp": self.timestamp,
            "os_info": self._get_os_info(),
            "hardware_info": self._get_hardware_info(),
            "network_info": self._get_network_info(),
            "process_info": self._get_process_info(),
            "user_info": self._get_user_info(),
            "service_info": self._get_service_info(),
            "environment_info": self._get_environment_info(),
        }
        print("[+] 收集完成")
        return self.info
    #操作系统信息
    def _get_os_info(self):
        uname = platform.uname()
        return {
            "操作系统": uname.system,
            "计算机名": uname.node,
            "内核版本": uname.release,
            "系统版本号": uname.version,
            "系统架构": uname.machine,
            "处理器": uname.processor or platform.processor(),
            "平台信息": platform.platform(),
        }
    #硬件信息
    def _get_hardware_info(self):
        try:
            memory = psutil.virtual_memory()
            disk = psutil.disk_usage("C:\\" if platform.system() == "Windows" else "/")
            return {
                "CPU": {
                    "逻辑核心数": psutil.cpu_count(logical=True),
                    "物理核心数": psutil.cpu_count(logical=False),
                    "使用率": f"{psutil.cpu_percent(interval=0.3)}%",
                },
                "内存": {
                    "总量": self._format_bytes(memory.total),
                    "可用": self._format_bytes(memory.available),
                    "已用": self._format_bytes(memory.used),
                    "使用率": f"{memory.percent}%",
                },
                "磁盘": {
                    "总量": self._format_bytes(disk.total),
                    "已用": self._format_bytes(disk.used),
                    "可用": self._format_bytes(disk.free),
                    "使用率": f"{disk.percent}%",
                },
            }
        except Exception as e:
            return {"错误": str(e)}

    def _get_network_info(self):
        family_map = {socket.AF_INET: "IPv4", socket.AF_INET6: "IPv6"}   #2: "IPv4"  23: "IPv6"
        info = {
            "主机名": self._safe(socket.gethostname, "N/A"),
            "主要IP": self._safe(lambda: socket.gethostbyname(socket.gethostname()), "N/A"),
        }

        interfaces = {}
        #psutil.net_if_addrs() 会返回所有网卡的地址信息。  iface：网卡名，addrs：该网卡的多个地址项
        for iface, addrs in self._safe(psutil.net_if_addrs, {}).items():      #.items() 的核心作用就是方便遍历字典时，同时拿到键和值
            rows = []
            for addr in addrs:  #  遍历
                if addr.family in family_map:  #  过滤（只处理 IPv4/IPv6）
                    row = {  # 构造字典
                        "类型": family_map[addr.family],
                        "地址": addr.address,
                        "子网掩码": addr.netmask
                    }
                    rows.append(row)  # 加入列表
            if rows:
                interfaces[iface] = rows
        info["网络接口"] = interfaces

        connections = []
        #psutil.net_connections(kind="inet") 会列出当前系统的 IP 网络连接
        for conn in self._safe(lambda: psutil.net_connections(kind="inet"), []):
            if conn.type == socket.SOCK_STREAM:
                proto = "TCP"
            elif conn.type == socket.SOCK_DGRAM:
                proto = "UDP"
            else:
                proto = "其他"

            #去掉那些只提供服务、没有实际数据传输的“死连接”（监听端口）
            #UDP 是无连接的，psutil 返回的 UDP 连接 status 通常是 "NONE"
            if proto == "TCP" and conn.status == "LISTEN":
                continue
            connections.append({
                "类型": proto,
                "本地地址": f"{conn.laddr.ip}:{conn.laddr.port}" if conn.laddr else "N/A",
                "远程地址": f"{conn.raddr.ip}:{conn.raddr.port}" if conn.raddr else "N/A",
                "状态": conn.status if conn.status != "NONE" else "UDP(无状态)",
                "进程PID": conn.pid,
            })
        info["连接列表"] = connections[:50]
        info["连接总数"] = len(connections)

        net_io = self._safe(psutil.net_io_counters)
        info["IO统计"] = {} if not net_io else {
            "发送": self._format_bytes(net_io.bytes_sent),
            "接收": self._format_bytes(net_io.bytes_recv),
            "发送包数": net_io.packets_sent,
            "接收包数": net_io.packets_recv,
            "接收错误": net_io.errin,
            "发送错误": net_io.errout,
            "接收丢包": net_io.dropin,
            "发送丢包": net_io.dropout
        }
        return info

    def _get_process_info(self):
        result = {"总进程数": 0, "CPU TOP5": [], "内存 TOP5": []}
        try:
            procs = []
            #psutil.process_iter 不会一次性把所有进程返回，而是返回一个生成器，需要迭代它
            for proc in psutil.process_iter(["pid", "name", "memory_percent"]):  #psutil.process_iter它会遍历系统中的每一个进程
                #这是 psutil 的硬性规定：cpu_percent() 计算的是两次调用之间的时间差内的 CPU 使用率
                # 第一次调用相当于“按下秒表归零”，返回 0.0。必须再调用第二次，才能拿到真实的增量百分比
                self._safe(lambda p=proc: p.cpu_percent(), 0)
                procs.append(proc)

            time.sleep(0.1)
            rows = []
            for proc in procs:
                try:
                    item = proc.info   #拿回预先抓好的 pid、name、memory_percent
                    item["cpu_percent"] = proc.cpu_percent()   # 第二次调用，拿到真值
                    name = (item.get("name") or "").lower()    #lower() 将最终拿到的字符串全部转换为小写字母
                    # 踢掉 System Idle Process（Windows 的空闲进程，CPU占用通常 90%+）
                    if "system idle process" in name or name == "system":
                        continue
                    rows.append(item)
                except Exception:
                    continue

            result["总进程数"] = len(rows)
            result["CPU TOP5"] = self._top_n(rows, "cpu_percent")
            result["内存 TOP5"] = self._top_n(rows, "memory_percent")
        except Exception as e:
            result["错误"] = str(e)
        return result

    def _get_user_info(self):
        users = []
        for user in self._safe(psutil.users, []):  #psutil.users() 返回当前已登录会话
            users.append({
                "用户名": user.name,
                "终端": user.terminal,
                "来源主机": user.host,
                "登录时间": datetime.datetime.fromtimestamp(user.started).strftime("%Y-%m-%d %H:%M:%S"),  #把 Unix 时间戳转换为人类可读时间
                #datetime.datetime.fromtimestamp() 是一个类方法，专门用来把 Unix 时间戳“翻译”成 Python 能识别的 datetime 对象
                #.strftime() 是 datetime 对象的字符串格式化方法（String Format Time）
            })
        return {"活跃用户": users, "用户总数": len(users)}

    def _get_service_info(self):
        result = {"服务列表": [], "服务总数": 0}
        try:
            services = []
            #win_service_iter() 不会一次性把所有进程返回，而是返回一个生成器，需要迭代它
            for svc in psutil.win_service_iter():
                try:
                    services.append({
                        "名称": svc.name(),
                        "状态": svc.status(),
                        "启动类型": svc.start_type(),
                    })
                except Exception:
                    continue
            result["服务列表"] = services
            result["服务总数"] = len(services)
        except Exception as e:
            result["错误"] = str(e)
        return result

    def _get_environment_info(self):
        keys = ["HOME", "USER", "USERNAME", "COMPUTERNAME", "LANG", "TZ"]
        return {
            "Python版本": sys.version,
            "Python路径": sys.executable,
            "工作目录": os.getcwd(),
            "PATH变量": os.environ.get("PATH", "").split(os.pathsep),  #split() 的作用 它会把一个字符串按某个分隔符拆开，变成列表  os.pathsep 表示系统默认的路径分隔符
            "重要环境变量": {k: os.environ[k] for k in keys if os.environ.get(k)},
        }

    def _append_kv_section(self, report, title, data):
        report.append(title)
        for k, v in data.items():
            report.append(f"  {k}: {v}")
        report.append("")

    def generate_report(self):
        info = self.info
        report = ["=" * 70, "本地信息收集报告", "=" * 70, f"生成时间: {self.timestamp}", "=" * 70, ""]

        self._append_kv_section(report, "1. 操作系统信息", info.get("os_info", {}))

        hw = info.get("hardware_info", {})
        report.append("2. 硬件信息")
        for name in ["CPU", "内存", "磁盘"]:
            report.append(f"  {name}:")
            for k, v in hw.get(name, {}).items():
                report.append(f"    {k}: {v}")
        report.append("")

        net = info.get("network_info", {})
        report.append("3. 网络信息")
        report.append(f"  主机名: {net.get('主机名', 'N/A')}")
        report.append(f"  主要IP: {net.get('主要IP', 'N/A')}")
        report.append(f"  连接总数: {net.get('连接总数', 0)}")
        for iface, addrs in net.get("网络接口", {}).items():
            report.append(f"  {iface}:")
            for addr in addrs:
                report.append(f"    {addr['类型']}: {addr['地址']} / {addr['子网掩码']}")
        report.append("  前10条连接:")
        for i, conn in enumerate(net.get("连接列表", [])[:10], 1):
            report.append(f"    {i}. PID:{conn['进程PID']} {conn['类型']} {conn['本地地址']} -> {conn['远程地址']} [{conn['状态']}]")
        for k, v in net.get("IO统计", {}).items():
            report.append(f"  {k}: {v}")
        report.append("")

        proc = info.get("process_info", {})
        report.append("4. 进程信息")
        report.append(f"  总进程数: {proc.get('总进程数', 0)}")
        report.append("  CPU TOP5:")
        for i, p in enumerate(proc.get("CPU TOP5", []), 1):
            report.append(f"    {i}. PID:{p.get('pid')} {p.get('name')} CPU:{p.get('cpu_percent', 0):.1f}% MEM:{p.get('memory_percent', 0):.1f}%")
        report.append("  内存 TOP5:")
        for i, p in enumerate(proc.get("内存 TOP5", []), 1):
            report.append(f"    {i}. PID:{p.get('pid')} {p.get('name')} MEM:{p.get('memory_percent', 0):.1f}%")
        report.append("")

        user = info.get("user_info", {})
        report.append("5. 用户信息")
        report.append(f"  用户总数: {user.get('用户总数', 0)}")
        for u in user.get("活跃用户", []):
            report.append(f"    {u['用户名']} | {u['终端']} | {u['来源主机']} | {u['登录时间']}")
        report.append("")

        svc = info.get("service_info", {})
        report.append("6. 服务信息")
        report.append(f"  服务总数: {svc.get('服务总数', 0)}")
        for i, s in enumerate(svc.get("服务列表", [])[:10], 1):
            report.append(f"    {i}. {s['名称']} [{s['状态']}] ({s['启动类型']})")
        report.append("")

        env = info.get("environment_info", {})
        report.append("7. 环境信息")
        report.append(f"  Python版本: {env.get('Python版本', 'N/A')}")
        report.append(f"  Python路径: {env.get('Python路径', 'N/A')}")
        report.append(f"  工作目录: {env.get('工作目录', 'N/A')}")
        report.append("  重要环境变量:")
        for k, v in env.get("重要环境变量", {}).items():
            report.append(f"    {k}: {v}")

        report.append("  PATH变量:")
        for p in env.get("PATH变量", []):
            report.append(f"    {p}")


        report.append("")
        report.extend(["=" * 70, "报告生成完毕", "=" * 70])
        return "\n".join(report)


def main():
    collector = LocalInfoCollector()
    collector.collect_all()
    report = collector.generate_report()
    print(report)

    filename = f"report_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
    with open(filename, "w", encoding="utf-8") as f:
        f.write(report)
    print(f"\n[+] 报告已保存到: {filename}")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[!] 用户中断程序")
    except Exception as e:
        print(f"\n[!] 程序异常: {e}")
