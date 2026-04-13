#!/usr/bin/env python3
"""
AWS Resource Cleanup Script - For automated resource cleanup
WARNING: This script performs destructive actions. Use with caution!
"""

import os
import sys
import logging
import argparse
from datetime import datetime
from typing import Dict, List, Any

from ec2_checker import EC2Checker
from ebs_checker import EBSChecker
from eip_checker import EIPChecker
from cloudwatch_utils import CloudWatchUtils
from slack_notifier import SlackNotifier


class AWSResourceCleaner:
    """Automated cleanup class for AWS resources."""
    
    def __init__(self, regions: List[str] = None):
        self.regions = regions or [os.getenv('AWS_DEFAULT_REGION', 'us-east-1')]
        self.logger = self._setup_logging()
        self.slack_notifier = SlackNotifier()
        self.cloudwatch_utils = CloudWatchUtils()
        
        # Initialize checkers
        self.ec2_checker = EC2Checker(self.cloudwatch_utils)
        self.ebs_checker = EBSChecker()
        self.eip_checker = EIPChecker()
        
        # Safety settings
        self.require_confirmation = os.getenv('REQUIRE_CONFIRMATION', 'true').lower() == 'true'
        self.create_snapshots = os.getenv('CREATE_SNAPSHOTS_BEFORE_DELETE', 'true').lower() == 'true'
        
    def _setup_logging(self) -> logging.Logger:
        """Setup logging configuration."""
        log_level = os.getenv('LOG_LEVEL', 'INFO')
        logging.basicConfig(
            level=getattr(logging, log_level),
            format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
            handlers=[
                logging.FileHandler('aws_resource_cleanup.log'),
                logging.StreamHandler(sys.stdout)
            ]
        )
        return logging.getLogger(__name__)
    
    def cleanup_all_resources(self, dry_run: bool = True) -> Dict[str, Any]:
        """Perform cleanup on all resources across specified regions."""
        self.logger.info(f"Starting AWS resource cleanup for regions: {self.regions}")
        
        if dry_run:
            self.logger.warning("DRY RUN MODE - No actual changes will be made")
        else:
            self.logger.warning("LIVE MODE - Actual changes will be made!")
            
            if self.require_confirmation:
                response = input("Are you sure you want to proceed with cleanup? (yes/no): ")
                if response.lower() != 'yes':
                    self.logger.info("Cleanup cancelled by user")
                    return {'status': 'cancelled', 'reason': 'User confirmation not received'}
        
        cleanup_results = {
            'timestamp': datetime.utcnow().isoformat(),
            'dry_run': dry_run,
            'regions': {},
            'summary': {
                'stopped_instances': 0,
                'deleted_volumes': 0,
                'released_eips': 0,
                'created_snapshots': 0,
                'total_savings': 0.0
            }
        }
        
        for region in self.regions:
            self.logger.info(f"Processing region: {region}")
            region_results = {
                'stopped_instances': [],
                'deleted_volumes': [],
                'released_eips': [],
                'created_snapshots': [],
                'errors': []
            }
            
            try:
                # Cleanup EC2 instances
                stopped_instances = self.ec2_checker.stop_unused_instances(region, dry_run=dry_run)
                region_results['stopped_instances'] = stopped_instances
                cleanup_results['summary']['stopped_instances'] += len(stopped_instances)
                
                # Create snapshots before volume cleanup (if enabled)
                if self.create_snapshots and not dry_run:
                    snapshots = self.ebs_checker.create_volume_snapshots(region, dry_run=False)
                    region_results['created_snapshots'] = snapshots
                    cleanup_results['summary']['created_snapshots'] += len(snapshots)
                elif dry_run:
                    snapshots = self.ebs_checker.create_volume_snapshots(region, dry_run=True)
                    region_results['created_snapshots'] = snapshots
                    cleanup_results['summary']['created_snapshots'] += len(snapshots)
                
                # Cleanup EBS volumes
                deleted_volumes = self.ebs_checker.delete_unused_volumes(region, dry_run=dry_run)
                region_results['deleted_volumes'] = deleted_volumes
                cleanup_results['summary']['deleted_volumes'] += len(deleted_volumes)
                
                # Cleanup Elastic IPs
                released_eips = self.eip_checker.release_unused_eips(region, dry_run=dry_run)
                region_results['released_eips'] = released_eips
                cleanup_results['summary']['released_eips'] += len(released_eips)
                
                cleanup_results['regions'][region] = region_results
                
            except Exception as e:
                self.logger.error(f"Error during cleanup in region {region}: {str(e)}")
                region_results['errors'].append(str(e))
                cleanup_results['regions'][region] = region_results
        
        # Send cleanup notification
        if not dry_run:
            self._send_cleanup_notification(cleanup_results)
        
        return cleanup_results
    
    def cleanup_ec2_instances(self, region: str, dry_run: bool = True) -> List[str]:
        """Clean up unused EC2 instances in a specific region."""
        self.logger.info(f"Cleaning up EC2 instances in {region}")
        
        if dry_run:
            self.logger.warning("DRY RUN MODE - No instances will be stopped")
        
        return self.ec2_checker.stop_unused_instances(region, dry_run=dry_run)
    
    def cleanup_ebs_volumes(self, region: str, dry_run: bool = True, create_snapshots: bool = None) -> List[str]:
        """Clean up unused EBS volumes in a specific region."""
        self.logger.info(f"Cleaning up EBS volumes in {region}")
        
        if dry_run:
            self.logger.warning("DRY RUN MODE - No volumes will be deleted")
        
        # Create snapshots before deletion if requested
        if create_snapshots is None:
            create_snapshots = self.create_snapshots
        
        if create_snapshots and not dry_run:
            self.logger.info("Creating snapshots before volume deletion")
            snapshots = self.ebs_checker.create_volume_snapshots(region, dry_run=False)
            self.logger.info(f"Created {len(snapshots)} snapshots")
        elif dry_run:
            snapshots = self.ebs_checker.create_volume_snapshots(region, dry_run=True)
            self.logger.info(f"Would create {len(snapshots)} snapshots")
        
        return self.ebs_checker.delete_unused_volumes(region, dry_run=dry_run)
    
    def cleanup_elastic_ips(self, region: str, dry_run: bool = True) -> List[str]:
        """Clean up unused Elastic IPs in a specific region."""
        self.logger.info(f"Cleaning up Elastic IPs in {region}")
        
        if dry_run:
            self.logger.warning("DRY RUN MODE - No EIPs will be released")
        
        return self.eip_checker.release_unused_eips(region, dry_run=dry_run)
    
    def _send_cleanup_notification(self, results: Dict[str, Any]):
        """Send cleanup results notification to Slack."""
        try:
            # Format cleanup results for Slack
            message = {
                "text": f"AWS Resource Cleanup Completed",
                "attachments": [
                    {
                        "color": "good" if results['summary']['stopped_instances'] + 
                                 results['summary']['deleted_volumes'] + 
                                 results['summary']['released_eips'] > 0 else "warning",
                        "fields": [
                            {
                                "title": "Cleanup Summary",
                                "value": f"Stopped Instances: {results['summary']['stopped_instances']}\n"
                                        f"Deleted Volumes: {results['summary']['deleted_volumes']}\n"
                                        f"Released EIPs: {results['summary']['released_eips']}\n"
                                        f"Created Snapshots: {results['summary']['created_snapshots']}",
                                "short": True
                            },
                            {
                                "title": "Regions Processed",
                                "value": ", ".join(results['regions'].keys()),
                                "short": True
                            }
                        ],
                        "footer": "AWS Resource Cleanup",
                        "ts": datetime.now().timestamp()
                    }
                ]
            }
            
            # Send using SlackNotifier
            if self.slack_notifier._is_configured():
                import requests
                response = requests.post(
                    self.slack_notifier.webhook_url,
                    json=message,
                    timeout=30
                )
                response.raise_for_status()
                self.logger.info("Cleanup notification sent to Slack")
            else:
                self.logger.warning("Slack not configured, skipping notification")
                
        except Exception as e:
            self.logger.error(f"Failed to send cleanup notification: {str(e)}")
    
    def generate_cleanup_report(self, results: Dict[str, Any], format_type: str = 'json') -> str:
        """Generate cleanup report."""
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        if format_type.lower() == 'csv':
            return self._generate_csv_cleanup_report(results, timestamp)
        else:
            return self._generate_json_cleanup_report(results, timestamp)
    
    def _generate_json_cleanup_report(self, results: Dict[str, Any], timestamp: str) -> str:
        """Generate JSON cleanup report."""
        import json
        
        filename = f'aws_cleanup_report_{timestamp}.json'
        with open(filename, 'w') as f:
            json.dump(results, f, indent=2, default=str)
        
        return filename
    
    def _generate_csv_cleanup_report(self, results: Dict[str, Any], timestamp: str) -> str:
        """Generate CSV cleanup report."""
        import csv
        import io
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        # Header
        writer.writerow([
            'Region', 'Resource Type', 'Resource ID', 'Action', 
            'Status', 'Timestamp'
        ])
        
        # Data rows
        for region, region_data in results['regions'].items():
            # Stopped instances
            for instance_id in region_data.get('stopped_instances', []):
                writer.writerow([region, 'EC2 Instance', instance_id, 'Stopped', 'Success', results['timestamp']])
            
            # Deleted volumes
            for volume_id in region_data.get('deleted_volumes', []):
                writer.writerow([region, 'EBS Volume', volume_id, 'Deleted', 'Success', results['timestamp']])
            
            # Released EIPs
            for eip_id in region_data.get('released_eips', []):
                writer.writerow([region, 'Elastic IP', eip_id, 'Released', 'Success', results['timestamp']])
            
            # Created snapshots
            for snapshot_id in region_data.get('created_snapshots', []):
                writer.writerow([region, 'EBS Snapshot', snapshot_id, 'Created', 'Success', results['timestamp']])
        
        filename = f'aws_cleanup_report_{timestamp}.csv'
        with open(filename, 'w') as f:
            f.write(output.getvalue())
        
        return filename


def main():
    """Main entry point."""
    parser = argparse.ArgumentParser(description='AWS Resource Cleanup Script')
    parser.add_argument('--regions', nargs='+', help='AWS regions to clean up')
    parser.add_argument('--dry-run', action='store_true', default=True,
                       help='Perform dry run (default: True)')
    parser.add_argument('--live', action='store_true',
                       help='Perform actual cleanup (overrides --dry-run)')
    parser.add_argument('--format', choices=['json', 'csv'], default='json',
                       help='Report format')
    parser.add_argument('--output-dir', default='.',
                       help='Output directory for reports')
    parser.add_argument('--no-snapshots', action='store_true',
                       help='Skip creating snapshots before volume deletion')
    parser.add_argument('--resource-type', choices=['ec2', 'ebs', 'eip', 'all'], default='all',
                       help='Type of resources to clean up')
    parser.add_argument('--region', help='Single region to clean up (for specific resource types)')
    
    args = parser.parse_args()
    
    # Determine if this is a live run
    dry_run = args.dry_run and not args.live
    
    if not dry_run:
        print("WARNING: This is a LIVE RUN. Resources will be modified or deleted!")
        print("Press Ctrl+C to cancel within 10 seconds...")
        import time
        try:
            time.sleep(10)
        except KeyboardInterrupt:
            print("\nCleanup cancelled by user")
            sys.exit(0)
    
    # Initialize cleaner
    cleaner = AWSResourceCleaner(regions=args.regions)
    
    if args.resource_type == 'all':
        # Clean up all resources
        results = cleaner.cleanup_all_resources(dry_run=dry_run)
    elif args.region:
        # Clean up specific resource type in specific region
        if args.resource_type == 'ec2':
            resources = cleaner.cleanup_ec2_instances(args.region, dry_run=dry_run)
            results = {'stopped_instances': resources}
        elif args.resource_type == 'ebs':
            resources = cleaner.cleanup_ebs_volumes(args.region, dry_run=dry_run, create_snapshots=not args.no_snapshots)
            results = {'deleted_volumes': resources}
        elif args.resource_type == 'eip':
            resources = cleaner.cleanup_elastic_ips(args.region, dry_run=dry_run)
            results = {'released_eips': resources}
    else:
        print("Error: --region is required when --resource-type is not 'all'")
        sys.exit(1)
    
    # Generate report
    os.chdir(args.output_dir)
    if args.resource_type == 'all':
        report_file = cleaner.generate_cleanup_report(results, args.format)
    else:
        # Simple report for single resource type
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        report_file = f'cleanup_{args.resource_type}_{timestamp}.txt'
        with open(report_file, 'w') as f:
            f.write(f"Cleanup Results - {args.resource_type.upper()}\n")
            f.write(f"Region: {args.region}\n")
            f.write(f"Dry Run: {dry_run}\n")
            f.write(f"Timestamp: {datetime.utcnow().isoformat()}\n\n")
            for resource_type, resources in results.items():
                f.write(f"{resource_type.replace('_', ' ').title()}: {len(resources)}\n")
                for resource in resources:
                    f.write(f"  - {resource}\n")
    
    print(f"Cleanup report generated: {report_file}")
    
    # Print summary
    if args.resource_type == 'all':
        summary = results['summary']
        print(f"\nCleanup Summary:")
        print(f"  Stopped instances: {summary['stopped_instances']}")
        print(f"  Deleted volumes: {summary['deleted_volumes']}")
        print(f"  Released EIPs: {summary['released_eips']}")
        print(f"  Created snapshots: {summary['created_snapshots']}")
    else:
        total_resources = sum(len(resources) for resources in results.values())
        print(f"\nCleanup Summary:")
        print(f"  Total resources processed: {total_resources}")
    
    if dry_run:
        print(f"\nThis was a DRY RUN. No actual changes were made.")
        print(f"To perform actual cleanup, run with --live flag")


if __name__ == '__main__':
    main()
