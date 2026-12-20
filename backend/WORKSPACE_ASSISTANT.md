# Workspace assistant

## Profile and memory

Open My profile from the workspace header. Contact email and phone are separate from authentication. Saved details are self-confirmed. To enable optional SMS verification on the backend, configure TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN and TWILIO_VERIFY_SERVICE_SID for a Twilio Verify service. Changing a number clears its previous verification. SMS messages can incur provider charges.

Both prompt boxes save questions and text replies, including document excerpts, to the workspace database. File conversions save the prompt and a completion note. Downloadable output and one-time attachments are not kept in chat history. The side assistant shows the latest 20 turns and loads older replies on demand. Clear memory deletes that account’s stored turns across roles. Profile fields are not supplied to the model. A related previous general question and answer may be sent with a follow-up to the configured language model. HR record excerpts remain local unless HR_AI_USE_RECORDS is enabled.

Both prompt boxes use the signed-in HR session. Click + to attach one file, then type a question or instruction. Use Shift+Enter for a new line in the main box. Results appear as download links in the reply.

- Ask “What is my net pay?” to search personal and all-staff feeds, policies, announcements and documents. HR can name one account using its exact username or select a specific document. The assistant does not calculate payroll.
- Refer to a saved record by number, e.g. “What was my net pay on payslip #12?” Attachments apply to one request. Use TXT, DOCX, CSV, XLSX (active sheet) or a searchable PDF up to 5 MB. Extraction covers up to 150 PDF pages and the first 500,000 characters. Scans need OCR beforehand. Explicit “upload to HR” (employee) or “upload to username” (admin) saves a supported document for HR and the recipient.
- Paste “Text to Word: Meeting notes” or “Create Excel: Name,Hours” followed by data rows. Use commas, tabs, semicolons or pipes for columns. To convert an attachment, try “Convert to PDF” or “Convert to CSV”.
- Record answers use local keyword ranking and verbatim excerpts by default. The highest ranked passage may be incomplete. Verify the date and employee in the cited record. The assistant does not reconcile conflicting records.
- General questions without a record match use NVIDIA_API_KEY with NVIDIA Nemotron 3.5 Lightning. NVIDIA_CHAT_MODEL overrides the NVIDIA model. If NVIDIA is unavailable, the assistant tries Groq using GROQ_API_KEY and optional HR_CHAT_MODEL. HR_AI_USE_RECORDS=1 permits sending questions and up to three matching record excerpts to these providers. Leave it unset to keep retrieved text local. Review organizational privacy requirements before enabling it.
- FFmpeg with libx264 and libmp3lame is included in Docker. Media inputs can be up to 25 MB. PDF to DOCX transfers text and page breaks. Image to MP4 creates a five-second zoom. “Extract a frame at 3 seconds” returns a JPG. Video to MP3 extracts the soundtrack including speech.
- “Create an image of a forest” sends the description to Pollinations by default. Keep private information out of visual prompts. Text to video uses a generated image with camera motion unless HR_VIDEO_URL is set. HR_IMAGE_URL and HR_VIDEO_URL accept a JSON POST with a prompt field and return raw image or MP4 bytes respectively. Set HR_MEDIA_KEY for an optional bearer token. Attachments are processed locally for conversions.

Restart the backend after updating. Run `python -m unittest test_workspace` from the backend directory to exercise synthetic feed, document and conversion cases.

Before using production employee data, protect the legacy admin feed endpoints and rotate any secrets present in example configuration or version history. Workspace session checks apply to the new HR routes only.
