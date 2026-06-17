/**
 * recruiter-mailer — scheduled sender (Google Apps Script)
 * --------------------------------------------------------
 * Bound to your recruiter-mailer Google Sheet. Sends rows in the "Generated"
 * tab that are Approved=yes, not yet SENT, and whose scheduled_time (date+time)
 * is in the past. Runs on Google's servers via an HOURLY trigger — so your
 * computer does NOT need to be on.
 *
 * NOTE: Gmail's API/Apps Script cannot use Gmail's native "Schedule send"; this
 * trigger instead checks hourly and sends whatever is due. A row timed 11:00 is
 * sent by the run at the top of the next hour.
 *
 * ONE-TIME SETUP
 *   1. In the sheet:  Extensions -> Apps Script.  Delete any sample code and
 *      paste this whole file in. Save.
 *   2. Edit the CONFIG block below (RESUME_FILE_ID, SENDER_NAME, SIGNATURE).
 *   3. From the function dropdown pick  installHourlyTrigger  and click Run.
 *      Authorize when prompted (Gmail send + Drive read + Sheets).
 *   That's it. It now checks every hour and sends what's due.
 *
 * To stop: run  removeTriggers.
 * To test now: run  sendDueEmails  manually (sends anything already due).
 */

var CONFIG = {
  GENERATED_TAB: 'Generated',
  // Google Drive file id of your resume PDF. Open the file in Drive, the id is
  // the long part of the URL: drive.google.com/file/d/<THIS_ID>/view
  // Leave '' to send with no attachment.
  RESUME_FILE_ID: '',
  // Sender display name + signature (use \n for line breaks).
  SENDER_NAME: 'Your Name',
  SIGNATURE: 'Best regards,\nYour Name\n+91-XXXXXXXXXX | your.email@gmail.com\nlinkedin.com/in/your-handle',
  // Safety: most emails to send in a single hourly run.
  MAX_PER_RUN: 30
};

function installHourlyTrigger() {
  removeTriggers();
  ScriptApp.newTrigger('sendDueEmails').timeBased().everyHours(1).create();
  Logger.log('Hourly trigger installed for sendDueEmails().');
}

function removeTriggers() {
  ScriptApp.getProjectTriggers().forEach(function (t) {
    if (t.getHandlerFunction() === 'sendDueEmails') ScriptApp.deleteTrigger(t);
  });
  Logger.log('Removed existing sendDueEmails triggers.');
}

function sendDueEmails() {
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sheet = ss.getSheetByName(CONFIG.GENERATED_TAB);
  if (!sheet) { Logger.log('No tab named ' + CONFIG.GENERATED_TAB); return; }

  var data = sheet.getDataRange().getValues();
  if (data.length < 2) { Logger.log('No data rows.'); return; }

  var headers = data[0];
  var col = {};
  headers.forEach(function (h, i) { col[String(h).trim()] = i; });

  var required = ['email', 'Subject', 'Body', 'Approved', 'Status', 'Sent At', 'scheduled_time'];
  for (var n = 0; n < required.length; n++) {
    if (col[required[n]] === undefined) {
      Logger.log('Missing required column: ' + required[n]);
      return;
    }
  }

  var resumeBlob = null;
  if (CONFIG.RESUME_FILE_ID) {
    try { resumeBlob = DriveApp.getFileById(CONFIG.RESUME_FILE_ID).getBlob(); }
    catch (e) { Logger.log('Could not load resume (' + CONFIG.RESUME_FILE_ID + '): ' + e); }
  }

  var now = new Date();
  var sent = 0;
  for (var r = 1; r < data.length; r++) {
    if (sent >= CONFIG.MAX_PER_RUN) { Logger.log('Hit MAX_PER_RUN; rest waits for next run.'); break; }
    var row = data[r];
    var approved = String(row[col['Approved']]).trim().toLowerCase();
    var status = String(row[col['Status']]).trim();
    var email = String(row[col['email']]).trim();

    if (approved !== 'yes' && approved !== 'y' && approved !== 'true') continue;
    if (status === 'SENT') continue;
    if (!email) continue;

    var when = parseWhen_(row[col['scheduled_time']]);
    if (when && when > now) continue; // not due yet

    var subject = String(row[col['Subject']]).trim();
    var body = String(row[col['Body']]).trim();
    if (!subject || !body) { row[col['Status']] = 'FAILED: empty subject/body'; continue; }
    if (CONFIG.SIGNATURE) body = body + '\n\n' + CONFIG.SIGNATURE;

    try {
      var opts = { name: CONFIG.SENDER_NAME, htmlBody: markdownToHtml_(body) };
      if (resumeBlob) opts.attachments = [resumeBlob];
      GmailApp.sendEmail(email, subject, body, opts);  // body = plain-text fallback
      row[col['Status']] = 'SENT';
      row[col['Sent At']] = Utilities.formatDate(new Date(), Session.getScriptTimeZone(), "yyyy-MM-dd'T'HH:mm:ss");
      sent++;
    } catch (e) {
      row[col['Status']] = 'FAILED: ' + e;
    }
  }

  // Persist Status / Sent At changes in one write.
  sheet.getRange(1, 1, data.length, headers.length).setValues(data);
  Logger.log('Sent ' + sent + ' email(s).');
}

/** Light markdown -> HTML. Mirrors src/recruiter_mailer/format_email.py. */
function markdownToHtml_(text) {
  var t = String(text || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  t = t.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2">$1</a>');
  t = t.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  t = t.replace(/__([^_]+)__/g, '<strong>$1</strong>');
  t = t.replace(/(?<!\*)\*([^*\n]+)\*(?!\*)/g, '<em>$1</em>');
  t = t.replace(/(?<!_)_([^_\n]+)_(?!_)/g, '<em>$1</em>');
  t = t.replace(/(?<!["=>])(https?:\/\/[^\s<]+)/g, '<a href="$1">$1</a>');
  var lines = t.split('\n');
  for (var i = 0; i < lines.length; i++) {
    var s = lines[i].replace(/^\s+/, '');
    if (s.indexOf('- ') === 0 || s.indexOf('* ') === 0 || s.indexOf('• ') === 0) {
      lines[i] = '&bull; ' + s.substring(2);
    }
  }
  return '<div style="font-family:Arial,sans-serif;font-size:14px;line-height:1.5;">'
    + lines.join('<br>') + '</div>';
}

/** Accept a Date cell or "YYYY-MM-DD HH:MM" text. Blank => due now. */
function parseWhen_(value) {
  if (value === '' || value === null || value === undefined) return null;
  if (Object.prototype.toString.call(value) === '[object Date]') return value;
  var s = String(value).trim();
  if (!s) return null;
  var d = new Date(s.replace(' ', 'T')); // treated as local (script) time
  if (isNaN(d.getTime())) {
    Logger.log('Unparseable scheduled_time, NOT sending for safety: ' + s);
    return new Date(8640000000000000); // far future => never due
  }
  return d;
}
