// Exercise the upstream HTTP routes without starting a public server.
import request from "supertest";
import {buildApp} from "@/app";
import {openDatabase, closeDatabase, sqlite} from "@/db/client";
import {runMigrations} from "@/db/migrate";
import {settingsService} from "@/features/settings";
import {settingsPatchSchema} from "@/features/settings/settings.validation";

openDatabase();
try {
  runMigrations(sqlite);
  const api = request(buildApp("/nowhere"));
  const post = async (path: string, data: object) => {
    const res = await api.post("/api/v1" + path).send(data);
    if (res.status >= 300) throw Error(JSON.stringify(res.body));
    return res.body;
  };
  if (process.argv[2] === "init") {
    settingsService.update(settingsPatchSchema.parse({
      business: {displayName:"Studio", currency:"USD", timezone:"UTC", email:"me@example.com"},
      email: {bccSelf:false}
    }));
    const client = await post("/clients", {name:"Test", email:"client@example.com"});
    console.log(client.id);
  } else if (process.argv[2] === "delete") {
    await api.delete("/api/v1/invoices/" + process.argv[3]).expect(204);
  } else {
    const invoice = await post("/invoices", {
      clientId:process.argv[3], description:"Test", createdAt:"2026-06-01",
      paymentDue:"2026-06-30", paymentTerms:29, markSent:false,
      items:[{name:"Design", quantity:1, price:100}]
    });
    console.log(invoice.currency);
    if (process.argv[2] === "send") {
      await post("/invoices/" + invoice.id + "/send", {
        to:"client@example.com", subject:"Invoice", body:"Test",
        attachPdf:false, version:invoice.version
      });
    }
  }
} finally {
  closeDatabase();
}
