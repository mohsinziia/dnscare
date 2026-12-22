"""Run with python lab.py. No external DNS or administrator privileges needed."""
from socketserver import UDPServer, BaseRequestHandler
from threading import Thread
from time import perf_counter
import dns.message
import dns.nameserver
import dns.rcode
import dns.rrset
import dns.rdatatype
import checker


class TestDNS(BaseRequestHandler):
    def handle(self):
        data, sock = self.request
        q = dns.message.from_wire(data)
        reply = dns.message.make_response(q, recursion_available=True)
        question = q.question[0]
        label = question.name.labels[-4]
        if label == b"missing":
            reply.set_rcode(dns.rcode.NXDOMAIN)
        elif label == b"failure":
            reply.set_rcode(dns.rcode.SERVFAIL)
        elif question.rdtype == dns.rdatatype.A:
            reply.answer.append(dns.rrset.from_text(question.name, 300, "IN", "A", "192.0.2.10"))
        sock.sendto(reply.to_wire(), self.client_address)


def main():
    with UDPServer(("127.0.0.1", 0), TestDNS) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        endpoint = dns.nameserver.Do53Nameserver(*server.server_address)
        try:
            for label, expected, rule in [("working", "OK", "R15"), ("missing", "NXDOMAIN", "R1"),
                                          ("failure", "SERVFAIL", "R3"), ("working", "OK", "R15")]:
                start = perf_counter()
                result = checker.run_check(label + ".demo.test", [{"name": "Lab", "ip": endpoint}])
                answer = result["records"]["A"]["Lab"]
                actual = [f["id"] for f in result["findings"]]
                print(result["domain"], answer["status"], answer["values"], actual,
                      round((perf_counter()-start)*1000, 1), "ms")
                values = ["192.0.2.10"] if expected == "OK" else []
                if answer["status"] != expected or answer["values"] != values or actual != [rule]:
                    raise RuntimeError(f"Expected {expected} and {rule}")
        finally:
            server.shutdown()


if __name__ == "__main__":
    main()
